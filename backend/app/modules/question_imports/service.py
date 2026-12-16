"""Historical V1 receipt replay and helpers shared with V3 imports."""

from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import ValidationError

from ...errors import ApiError
from ...subjects import SUBJECT_MESSAGE, SUBJECT_NOT_ALLOWED
from ..auth.service import timestamp
from ..media import repository as media_repository
from ..media import storage
from ..media.images import MAX_FILE_BYTES, inspect_image
from ..questions.content import validate_content
from . import repository
from .legacy import QuestionCreateRequest as LegacyQuestionCreateRequest
from .package import ParsedPackage, invalid, parse_package


@dataclass(frozen=True)
class VerifiedMedia:
    media_id: UUID
    mime_type: str
    extension: str


@dataclass(frozen=True)
class ValidatedPackage:
    questions: list
    media: dict[str, VerifiedMedia]


def media_id_for(teacher_id, package):
    return {
        path: uuid5(
            NAMESPACE_URL,
            f"https://qingjuan.invalid/question-import/v1/{teacher_id}/{package.package_id}/"
            f"{package.content_hash}/{path}",
        )
        for path in package.media
    }


def _resolve_images(value, ids, references, *, field="request"):
    if isinstance(value, dict):
        if value.get("type") == "image":
            if set(value) - {"type", "assetPath", "alt"} or not isinstance(
                value.get("assetPath"), str
            ):
                raise invalid(field, "图片块只接受 type、assetPath 和可选 alt")
            path = value["assetPath"]
            if path not in ids:
                raise invalid(field + ".assetPath", "引用的图片未包含在 assets/ 中")
            references.add(path)
            return {
                "type": "image",
                "mediaId": str(ids[path]),
                **({"alt": value["alt"]} if "alt" in value else {}),
            }
        return {
            key: _resolve_images(item, ids, references, field=field + "." + key)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [
            _resolve_images(item, ids, references, field=field + "." + str(index))
            for index, item in enumerate(value)
        ]
    return value


def validate_package(package: ParsedPackage, teacher_id):
    """Validate the historical V1 package reproduced by maintenance tooling."""
    if package.version != 1:
        raise invalid("version", "历史回执核验只接受版本1导入包")
    ids, references, models, errors = media_id_for(teacher_id, package), set(), [], []
    for index, question in enumerate(package.questions):
        try:
            local_references = set()
            request = _resolve_images(copy.deepcopy(question.request), ids, local_references)
            references.update(local_references)
            model = LegacyQuestionCreateRequest.model_validate(request)
            validate_content(model.content.model_dump(mode="json"))
            models.append(model)
        except ValidationError as failure:
            errors.extend(
                {
                    "field": f"questions.{index}.request."
                    + ".".join(str(part) for part in item["loc"])[:160],
                    "code": item["type"][:80],
                    "message": SUBJECT_MESSAGE
                    if item["type"] == SUBJECT_NOT_ALLOWED
                    else "缺少必填字段"
                    if item["type"] == "missing"
                    else "字段格式或取值不正确",
                    "importKey": question.import_key,
                }
                for item in failure.errors(include_input=False, include_context=False)[
                    : 100 - len(errors)
                ]
            )
        except ApiError as failure:
            for item in failure.fields or [
                {
                    "field": "request.content",
                    "code": failure.code,
                    "message": "题型、答案或图片数量不符合规则",
                }
            ]:
                errors.append(
                    {
                        **item,
                        "field": (f"questions.{index}." + item["field"])[:300],
                        "importKey": question.import_key,
                    }
                )
                if len(errors) >= 100:
                    break
        if len(errors) >= 100:
            break
    verified = {}
    for path, media in package.media.items():
        if len(errors) >= 100:
            break
        if path not in references:
            errors.append(
                {"field": path, "code": "unused_asset", "message": "图片没有被任何题目引用"}
            )
            continue
        try:
            data = media.path.read_bytes()
            mime, extension = inspect_image(data)
            verified[path] = VerifiedMedia(ids[path], mime, extension)
        except ApiError as failure:
            errors.append(
                {"field": path, "code": failure.code, "message": "图片无效、格式不支持或超过限制"}
            )
    if errors:
        raise ApiError("INVALID_IMPORT_PACKAGE", fields=errors[:100])
    return ValidatedPackage(models, verified)


def receipt_result(record):
    result = record["result_json"]
    return {
        "importId": str(record["id"]),
        "packageId": str(record["package_id"]),
        "replayed": True,
        "questionCount": result["questionCount"],
        "mediaCount": result["mediaCount"],
        "createdQuestionCount": 0,
        "createdMediaCount": 0,
        "items": result["items"],
        "createdAt": timestamp(record["created_at"]),
    }


def checked_receipt(conn, teacher_id, package):
    from ..question_import_jobs.repository import by_package

    if by_package(conn, teacher_id, package.package_id) is not None:
        raise ApiError("IMPORT_PACKAGE_CONFLICT")
    receipt = repository.find_receipt(conn, teacher_id, package.package_id)
    if receipt is not None and receipt["content_hash"] != package.content_hash:
        raise ApiError("IMPORT_PACKAGE_CONFLICT")
    return receipt


class QuestionImportService:
    def __init__(self, auth, media_root):
        self.auth, self.media_root = auth, Path(media_root)

    def _store_media(self, package, verified, teacher_id, conn):
        for path, item in package.media.items():
            check = verified[path]
            data = item.path.read_bytes()
            if len(data) > MAX_FILE_BYTES or hashlib.sha256(data).hexdigest() != item.sha256:
                raise ApiError("DEPENDENCY_UNAVAILABLE")
            key = f"{check.media_id.hex[:2]}/{check.media_id}.{check.extension}"
            try:
                key = storage.store_original(self.media_root, check.media_id, check.extension, data)
            except FileExistsError:
                # A previous rolled-back/unknown attempt may have published these exact bytes.
                if storage.read_original(self.media_root, key, item.size) != data:
                    raise ApiError("DEPENDENCY_UNAVAILABLE") from None
            if media_repository.find_media(conn, check.media_id) is not None:
                # Atomic receipts make metadata without its successful receipt inconsistent.
                raise ApiError("DEPENDENCY_UNAVAILABLE")
            media_repository.insert_media(
                conn,
                {
                    "id": check.media_id,
                    "original_name": PurePosixPath(path).name,
                    "storage_key": key,
                    "mime_type": check.mime_type,
                    "size_bytes": item.size,
                    "uploaded_by": teacher_id,
                },
            )

    def import_file(self, raw, csrf, fileobj):
        with (
            parse_package(fileobj) as package,
            self.auth.authorized(
                raw, csrf, check_write=True, teacher=True, admin=True, touch=False
            ) as (
                conn,
                user,
                _,
            ),
        ):
            receipt = checked_receipt(conn, user["id"], package)
            if receipt is None:
                raise ApiError("IMPORT_VERSION_CONVERSION_REQUIRED")
            return receipt_result(receipt)
