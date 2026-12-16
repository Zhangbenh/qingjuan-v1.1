"""V3 package validation using the shared bounded ZIP reader."""

import copy

from pydantic import ValidationError

from ...errors import ApiError
from ...subjects import SUBJECT_MESSAGE, SUBJECT_NOT_ALLOWED
from ..media.images import inspect_image
from ..question_imports.package import invalid, parse_package
from ..question_imports.service import (
    ValidatedPackage,
    VerifiedMedia,
    _resolve_images,
    media_id_for,
)
from ..questions.content import validate_content
from .schemas import V3QuestionRequest


def parse_v3(fileobj):
    return parse_package(fileobj, allowed_versions=(3,))


def validate_v3(package, teacher_id, subject):
    ids, references, models, errors = media_id_for(teacher_id, package), set(), [], []
    for index, question in enumerate(package.questions):
        try:
            if (
                isinstance(question.request.get("content"), dict)
                and "knowledgePointIds" in question.request["content"]
            ):
                raise invalid(
                    "request.content.knowledgePointIds", "版本3省略知识点编号，由教师在AI推荐后确认"
                )
            local = set()
            request = _resolve_images(copy.deepcopy(question.request), ids, local)
            references.update(local)
            model = V3QuestionRequest.model_validate(request)
            content = model.content.model_dump(mode="json")
            validate_content(content)
            if content["subject"] != subject:
                raise invalid("request.content.subject", "题目学科须与所选册书一致")
            models.append(model)
        except ValidationError as failure:
            errors.extend(
                {
                    "field": f"questions.{index}.request." + ".".join(map(str, e["loc"]))[:160],
                    "code": e["type"][:80],
                    "message": SUBJECT_MESSAGE
                    if e["type"] == SUBJECT_NOT_ALLOWED
                    else "完整题目字段缺失或取值不正确",
                    "importKey": question.import_key,
                }
                for e in failure.errors(include_input=False, include_context=False)[
                    : 100 - len(errors)
                ]
            )
        except ApiError as failure:
            errors.extend(
                {
                    **e,
                    "field": (f"questions.{index}." + e["field"])[:300],
                    "importKey": question.import_key,
                }
                for e in (
                    failure.fields
                    or [
                        {
                            "field": "request.content",
                            "code": failure.code,
                            "message": failure.message,
                        }
                    ]
                )[: 100 - len(errors)]
            )
        if len(errors) >= 100:
            break
    verified = {}
    for path, media in package.media.items():
        if len(errors) >= 100:
            break
        try:
            if path not in references:
                raise invalid(path, "图片没有被任何题目引用")
            mime, extension = inspect_image(media.path.read_bytes())
            verified[path] = VerifiedMedia(ids[path], mime, extension)
        except ApiError as failure:
            errors.append({"field": path, "code": failure.code, "message": failure.message})
    if errors:
        raise ApiError("INVALID_IMPORT_PACKAGE", fields=errors[:100])
    return ValidatedPackage(models, verified)
