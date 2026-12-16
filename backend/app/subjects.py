"""The only subject catalog. Add a subject here when the user asks for one."""

from pydantic_core import PydanticCustomError

SUBJECTS = (
    "语文",
    "数学",
    "英语",
    "科学",
    "生物",
    "地理",
    "物理",
    "化学",
    "信息科技",
)
DEFAULT_SUBJECT = "科学"
SUBJECT_NOT_ALLOWED = "subject_not_allowed"
SUBJECT_MESSAGE = "学科须从规定列表中选择：语文、数学、英语、科学、生物、地理、物理、化学、信息科技"


def require_subject(value: str) -> str:
    if value not in SUBJECTS:
        raise PydanticCustomError(SUBJECT_NOT_ALLOWED, SUBJECT_MESSAGE)
    return value


def public_field_message(item):
    if item["type"] == "missing":
        return "缺少必填字段"
    if item["type"] == SUBJECT_NOT_ALLOWED:
        return SUBJECT_MESSAGE
    return "字段格式或取值不正确"
