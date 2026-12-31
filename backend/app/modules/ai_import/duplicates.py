"""Whole-bank duplicate detection for AI import."""

from difflib import SequenceMatcher
from hashlib import sha256
from pathlib import Path
from uuid import UUID

from ..media import storage
from ..questions.content import to_public

_PUNCT = set(".,;:!?，。；：！？、\"\"''（）()[]【】《》<>·…—_")
_KEEP = set("+-*/=／×÷")


def normalize_text(value):
    text = "".join(ch for ch in (value or "") if not ch.isspace())
    import unicodedata

    text = unicodedata.normalize("NFKC", text).lower()
    chars = list(text)
    kept = []
    for index, char in enumerate(chars):
        if char in _KEEP:
            kept.append(char)
            continue
        if (
            char == "."
            and index > 0
            and index + 1 < len(chars)
            and chars[index - 1].isdigit()
            and chars[index + 1].isdigit()
        ):
            kept.append(char)
            continue
        if char in _PUNCT or unicodedata.category(char).startswith("P"):
            continue
        kept.append(char)
    return "".join(kept)


def _block_text(blocks, hashes):
    parts = []
    for block in blocks:
        if block["type"] == "text":
            parts.append(normalize_text(block.get("text", "")))
        else:
            media_id = str(block.get("mediaId") or block.get("media_id") or "")
            digest = hashes.get(media_id) or block.get("sha256") or media_id
            parts.append("img:" + digest)
    return "".join(parts)


def fingerprint(content, hashes):
    options = []
    for option in content.get("options") or []:
        options.append(_block_text(option.get("content") or [], hashes))
    answer = content.get("referenceAnswer")
    kind = content.get("questionType")
    if kind == "single" and isinstance(answer, str):
        matched = next((opt for opt in content.get("options") or [] if opt["id"] == answer), None)
        answer_text = _block_text(matched["content"], hashes) if matched else normalize_text(answer)
    elif kind == "multiple" and isinstance(answer, list):
        mapped = []
        by_id = {opt["id"]: opt for opt in content.get("options") or []}
        for item in answer:
            option = by_id.get(item)
            mapped.append(
                _block_text(option["content"], hashes) if option else normalize_text(item)
            )
        answer_text = "|".join(sorted(mapped))
    elif isinstance(answer, list):
        answer_text = "|".join(normalize_text(str(item)) for item in answer)
    else:
        answer_text = normalize_text("" if answer is None else str(answer))
    stem = _block_text(content.get("stem") or [], hashes)
    payload = "\n".join(
        [
            content.get("subject") or "",
            kind or "",
            stem,
            "|".join(sorted(options)),
            answer_text,
        ]
    )
    return {
        "stem": stem,
        "exact": sha256(payload.encode()).hexdigest(),
        "preview": "".join(
            block.get("text", "")
            for block in content.get("stem") or []
            if block.get("type") == "text"
        )[:240],
    }


class DuplicateIndex:
    def __init__(self, media_root):
        self.media_root = Path(media_root)
        self._media_hash = {}
        self._questions = {}

    def media_digest(self, media_id, storage_key, size_bytes):
        cached = self._media_hash.get(str(media_id))
        if cached:
            return cached
        data = storage.read_original(self.media_root, storage_key, size_bytes)
        digest = sha256(data).hexdigest()
        self._media_hash[str(media_id)] = digest
        return digest

    def load_hashes(self, conn, media_ids):
        hashes = {}
        if not media_ids:
            return hashes
        rows = conn.execute(
            "SELECT id,storage_key,size_bytes FROM public.media_files WHERE id=ANY(%s)",
            (list(media_ids),),
        ).fetchall()
        for row in rows:
            hashes[str(row["id"])] = self.media_digest(
                row["id"], row["storage_key"], row["size_bytes"]
            )
        return hashes

    def refresh(self, conn):
        rows = conn.execute(
            """SELECT q.*, coalesce(array_agg(link.point_id) FILTER (WHERE link.point_id IS NOT NULL),'{}') AS point_ids
               FROM public.questions q
               LEFT JOIN public.question_knowledge_links link ON link.question_id=q.id
               GROUP BY q.id"""
        ).fetchall()
        live = set()
        media_ids = set()
        publics = []
        for row in rows:
            live.add(row["id"])
            public = to_public(row)
            publics.append((row, public))
            for blocks in [public["stem"], *(opt["content"] for opt in public["options"])]:
                for block in blocks:
                    if block["type"] == "image":
                        media_ids.add(UUID(str(block["mediaId"])))
        hashes = self.load_hashes(conn, media_ids)
        for row, public in publics:
            stamp = row["updated_at"]
            cached = self._questions.get(row["id"])
            if cached and cached["updated_at"] == stamp:
                continue
            self._questions[row["id"]] = {
                "updated_at": stamp,
                "status": row["status"],
                "fingerprint": fingerprint(public, hashes),
            }
        for missing in set(self._questions) - live:
            self._questions.pop(missing, None)

    def compare(self, conn, content, *, exclude_id=None, extra_hashes=None):
        self.refresh(conn)
        media_ids = set()
        for blocks in [
            content.get("stem") or [],
            *(opt.get("content") or [] for opt in content.get("options") or []),
        ]:
            for block in blocks:
                if block.get("type") == "image" and block.get("mediaId"):
                    media_ids.add(UUID(str(block["mediaId"])))
        hashes = self.load_hashes(conn, media_ids)
        if extra_hashes:
            hashes.update({str(key): value for key, value in extra_hashes.items()})
        current = fingerprint(content, hashes)
        duplicate = None
        similar = []
        for question_id, item in self._questions.items():
            if exclude_id and question_id == exclude_id:
                continue
            other = item["fingerprint"]
            if other["exact"] == current["exact"]:
                duplicate = {
                    "questionId": str(question_id),
                    "status": item["status"],
                    "stemPreview": other["preview"],
                }
                break
            stem_ratio = SequenceMatcher(None, current["stem"][:2000], other["stem"][:2000]).ratio()
            same_stem = current["stem"] == other["stem"] and current["stem"]
            if stem_ratio >= 0.80 or same_stem:
                similar.append(
                    {
                        "questionId": str(question_id),
                        "status": item["status"],
                        "similarity": round(stem_ratio, 4),
                        "stemPreview": other["preview"],
                    }
                )
        similar.sort(key=lambda item: item["similarity"], reverse=True)
        if duplicate:
            return {"result": "duplicate", "duplicate": duplicate, "similar": []}
        if similar:
            return {"result": "similar", "duplicate": None, "similar": similar[:3]}
        return {"result": "none", "duplicate": None, "similar": []}
