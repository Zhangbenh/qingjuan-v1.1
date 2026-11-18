"""Bounded ZIP parsing and versioned content hashing, without database access."""

from __future__ import annotations

import hashlib
import json
import stat
import struct
import tempfile
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass
from decimal import Decimal, DecimalException
from pathlib import Path, PurePosixPath
from uuid import UUID

from ...errors import ApiError
from ..media.images import MAX_FILE_BYTES

MAX_ZIP_BYTES = 50 * 1024 * 1024
MAX_EXPANDED_BYTES = 100 * 1024 * 1024
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_MEDIA = 400
CHUNK_BYTES = 256 * 1024


def invalid(field="file", message="导入包结构不符合规范", *, import_key=None):
    issue = {"field": field[:300], "code": "INVALID_IMPORT_PACKAGE", "message": message}
    if import_key is not None:
        issue["importKey"] = import_key
    return ApiError("INVALID_IMPORT_PACKAGE", fields=[issue])


@dataclass(frozen=True)
class ImportQuestion:
    import_key: str
    source_number: str | None
    request: dict


@dataclass(frozen=True)
class PackageMedia:
    asset_path: str
    path: Path
    size: int
    sha256: str


@dataclass
class ParsedPackage:
    version: int
    package_id: UUID
    content_hash: str
    questions: list[ImportQuestion]
    media: dict[str, PackageMedia]
    _temporary: tempfile.TemporaryDirectory

    def close(self):
        self._temporary.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _constant(_):
    raise ValueError("non-finite JSON number")


def canonical_json(value):
    """Version 1 encoding: exact coefficient/exponent numbers; ordered arrays/text."""
    if value is None:
        return b"null"
    if isinstance(value, bool):
        return b"true" if value else b"false"
    if isinstance(value, (int, Decimal)):
        number = Decimal(value)
        if not number.is_finite():
            raise ValueError("non-finite number")
        sign, digits, exponent = number.as_tuple()
        digits = list(digits)
        while len(digits) > 1 and digits[-1] == 0:
            digits.pop()
            exponent += 1
        if not any(digits):
            sign, digits, exponent = 0, [0], 0
        return (("-" if sign else "") + "".join(map(str, digits)) + "e" + str(exponent)).encode()
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False).encode("utf-8")
    if isinstance(value, list):
        return b"[" + b",".join(canonical_json(item) for item in value) + b"]"
    if isinstance(value, dict):
        return (
            b"{"
            + b",".join(
                canonical_json(key) + b":" + canonical_json(value[key]) for key in sorted(value)
            )
            + b"}"
        )
    raise ValueError("unsupported JSON value")


def _safe_path(name, *, directory=False):
    if (
        not isinstance(name, str)
        or len(name) > 255
        or "\\" in name
        or any(unicodedata.category(char).startswith("C") for char in name)
    ):
        raise invalid(message="ZIP 文件路径不安全")
    if directory:
        if name != "assets/":
            raise invalid(message="ZIP 仅允许 assets/ 图片目录")
        return name
    path = PurePosixPath(name)
    if (
        name != path.as_posix()
        or path.is_absolute()
        or any(part in {".", ".."} for part in path.parts)
    ):
        raise invalid(message="ZIP 文件路径不安全")
    if name == "questions.json":
        return name
    if (
        len(path.parts) != 2
        or path.parts[0] != "assets"
        or path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}
        or ":" in name
    ):
        raise invalid(message="ZIP 只能包含 questions.json 和 assets/ 中的 PNG、JPEG、WebP")
    return name


def _envelope(document, allowed_versions):
    if not isinstance(document, dict) or set(document) != {"version", "packageId", "questions"}:
        raise invalid("questions.json", "JSON 顶层字段应为 version、packageId、questions")
    version = document["version"]
    if type(version) is int and version == 2:
        raise invalid("version", "版本2导入已停用，请使用版本3导入包")
    if type(version) is not int or version not in allowed_versions:
        raise invalid("version", "本入口支持的文件版本为 " + "/".join(map(str, allowed_versions)))
    try:
        if not isinstance(document["packageId"], str):
            raise TypeError("UUID string required")
        package_id = UUID(document["packageId"])
    except (ValueError, TypeError, AttributeError):
        raise invalid("packageId", "packageId 必须是固定的 UUID") from None
    questions = document["questions"]
    if not isinstance(questions, list) or not 1 <= len(questions) <= 100:
        raise invalid("questions", "每包须包含 1—100 道题")
    result, keys = [], set()
    for index, item in enumerate(questions):
        field = f"questions.{index}"
        if not isinstance(item, dict) or set(item) - {"importKey", "sourceNumber", "request"}:
            raise invalid(field, "题目条目字段不合法")
        key = item.get("importKey")
        if (
            not isinstance(key, str)
            or not key.strip()
            or len(key) > 100
            or any(unicodedata.category(char).startswith("C") for char in key)
            or key in keys
        ):
            raise invalid(field + ".importKey", "importKey 须为包内唯一的非空字符串（最多100字）")
        source = item.get("sourceNumber")
        if "sourceNumber" in item and (
            not isinstance(source, str)
            or not source.strip()
            or len(source) > 100
            or any(unicodedata.category(char).startswith("C") for char in source)
        ):
            raise invalid(
                field + ".sourceNumber", "原题号须为非空字符串（最多100字）", import_key=key
            )
        if not isinstance(item.get("request"), dict):
            raise invalid(field + ".request", "缺少题目 request 对象", import_key=key)
        keys.add(key)
        result.append(ImportQuestion(key, source, item["request"]))
    return package_id, result


def _check_directory(fileobj, size):
    """Count directory entries before ZipFile allocates one Python object per entry."""
    fileobj.seek(max(0, size - 65557))
    tail = fileobj.read(65557)
    offset = tail.rfind(b"PK\x05\x06")
    if offset < 0 or len(tail) - offset < 22:
        raise invalid(message="ZIP 缺少有效目录")
    _, disk, directory_disk, disk_count, count, length, start, comment = struct.unpack(
        "<4s4H2LH", tail[offset : offset + 22]
    )
    if (
        disk
        or directory_disk
        or count != disk_count
        or count > MAX_MEDIA + 2
        or len(tail) - offset != 22 + comment
        or start + length > size
    ):
        raise invalid(message="ZIP 目录、分卷或条目数量不合法")
    cursor, actual = start, 0
    while cursor < start + length:
        fileobj.seek(cursor)
        header = fileobj.read(46)
        if len(header) != 46 or header[:4] != b"PK\x01\x02":
            raise invalid(message="ZIP 目录条目无效")
        name, extra, note = struct.unpack("<3H", header[28:34])
        cursor += 46 + name + extra + note
        actual += 1
        if actual > MAX_MEDIA + 2 or cursor > start + length:
            raise invalid(message="ZIP 目录条目过多或不完整")
    if actual != count or cursor != start + length:
        raise invalid(message="ZIP 目录数量不一致")
    fileobj.seek(0)


def parse_package(fileobj, *, allowed_versions=(1,)):
    """Return an owned temporary package; callers must use `with` or `.close()`."""
    temporary = tempfile.TemporaryDirectory(prefix="qingjuan-question-import-")
    try:
        fileobj.seek(0, 2)
        size = fileobj.tell()
        fileobj.seek(0)
        if size > MAX_ZIP_BYTES:
            raise ApiError("PAYLOAD_TOO_LARGE")
        _check_directory(fileobj, size)
        media, json_bytes, expanded, aliases = {}, None, 0, set()
        with zipfile.ZipFile(fileobj) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_MEDIA + 2:
                raise invalid(message="ZIP 条目过多")
            for index, entry in enumerate(entries):
                name = _safe_path(entry.filename, directory=entry.is_dir())
                alias = unicodedata.normalize("NFC", name.rstrip("/")).casefold()
                mode = entry.external_attr >> 16
                if (
                    alias in aliases
                    or entry.flag_bits & 1
                    or stat.S_IFMT(mode) not in {0, stat.S_IFREG, stat.S_IFDIR}
                    or (entry.is_dir() and stat.S_IFMT(mode) == stat.S_IFREG)
                    or (not entry.is_dir() and stat.S_IFMT(mode) == stat.S_IFDIR)
                    or entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
                    or "\x00" in entry.orig_filename
                ):
                    raise invalid(message="ZIP 包含重复路径、链接、加密或不支持的条目")
                aliases.add(alias)
                if entry.is_dir():
                    if entry.file_size:
                        raise invalid(message="目录不能包含文件数据")
                    continue
                limit = MAX_JSON_BYTES if name == "questions.json" else MAX_FILE_BYTES
                if entry.file_size > limit:
                    raise invalid(name, "文件超过单项大小限制")
                target = Path(temporary.name) / str(index)
                digest, actual = hashlib.sha256(), 0
                with archive.open(entry) as source, target.open("xb") as destination:
                    while chunk := source.read(CHUNK_BYTES):
                        actual += len(chunk)
                        expanded += len(chunk)
                        if actual > limit or expanded > MAX_EXPANDED_BYTES:
                            raise invalid(name, "实际展开内容超过大小限制")
                        digest.update(chunk)
                        destination.write(chunk)
                if actual != entry.file_size:
                    raise invalid(name, "ZIP 文件长度不一致")
                if name == "questions.json":
                    json_bytes = target.read_bytes()
                else:
                    media[name] = PackageMedia(name, target, actual, digest.hexdigest())
                    if len(media) > MAX_MEDIA:
                        raise invalid(message="最多允许400张图片")
        if json_bytes is None:
            raise invalid("questions.json", "ZIP 根目录缺少 questions.json")
        document = json.loads(
            json_bytes.decode("utf-8"),
            parse_float=Decimal,
            parse_constant=_constant,
            object_pairs_hook=_object,
        )
        package_id, questions = _envelope(document, allowed_versions)
        # UUID spelling is presentation; its canonical value determines the batch identity.
        document["packageId"] = str(package_id)
        digest = hashlib.sha256(f"qingjuan-question-import-v{document['version']}\x00".encode())
        canonical = canonical_json(document)
        digest.update(len(canonical).to_bytes(8, "big"))
        digest.update(canonical)
        for name, item in sorted(media.items()):
            encoded = name.encode("utf-8")
            digest.update(len(encoded).to_bytes(4, "big"))
            digest.update(encoded)
            digest.update(bytes.fromhex(item.sha256))
        return ParsedPackage(
            document["version"], package_id, digest.hexdigest(), questions, media, temporary
        )
    except ApiError:
        temporary.cleanup()
        raise
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        zlib.error,
        DecimalException,
        EOFError,
        ValueError,
        UnicodeError,
        RecursionError,
        RuntimeError,
    ):
        temporary.cleanup()
        raise invalid(message="ZIP 或 JSON 无效、重复字段或编码错误") from None
    except OSError:
        temporary.cleanup()
        raise ApiError("DEPENDENCY_UNAVAILABLE") from None
