"""Shared object permission and optimistic-edit rules, independent of HTTP routing."""

from datetime import datetime

from ...access import is_admin
from ...errors import ApiError
from ..auth.service import timestamp
from . import repository


def require_visible(conn, classroom, actor, now):
    if classroom is None:
        raise ApiError("RESOURCE_NOT_FOUND")
    if is_admin(actor):
        return classroom
    if not repository.is_teaching(conn, classroom["id"], actor["id"], now):
        raise ApiError("RESOURCE_NOT_FOUND")
    return classroom


def require_manager(conn, classroom, actor, now, *, active=True):
    require_visible(conn, classroom, actor, now)
    if not is_admin(actor):
        raise ApiError("FORBIDDEN")
    if active and classroom["status"] != "active":
        raise ApiError("STATE_CONFLICT")
    return classroom


def check_updated(record, expected):
    if record["updated_at"] != datetime.fromisoformat(expected):
        raise ApiError("UPDATE_CONFLICT", current_updated_at=timestamp(record["updated_at"]))


def unique_error(error):
    code = {
        "classes_year_grade_number_key": "DUPLICATE_CLASS",
        "users_login_name_ci_key": "DUPLICATE_LOGIN_NAME",
        "users_identity_number_key": "DUPLICATE_IDENTITY_NUMBER",
        "class_members_active_key": "MEMBERSHIP_CONFLICT",
    }.get(error.diag.constraint_name)
    return ApiError(code) if code else ApiError("INTERNAL_ERROR")
