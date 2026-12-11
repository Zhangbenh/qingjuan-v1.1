"""Administrator account operations. The management lock and the database trigger both keep one active admin."""

from psycopg.errors import CheckViolation, UniqueViolation

from ...errors import ApiError
from ...security import hash_password, verify_password
from ..auth import repository as auth_repository
from ..auth.service import timestamp, utcnow
from ..classes.policies import check_updated, unique_error
from . import repository
from .audit import write_audit


def _attention(tasks):
    rows = tasks or []
    ungraded = sum(int(row["ungradedAttempts"]) for row in rows)
    return {
        "teachingClasses": [],
        "teachingClassCount": 0,
        "openTaskCount": sum(1 for row in rows if row["uncollected"]),
        "ungradedAttemptCount": ungraded,
        "attentionTasks": [
            {
                "taskId": str(row["taskId"]),
                "title": row["title"],
                "uncollected": bool(row["uncollected"]),
                "ungradedAttempts": int(row["ungradedAttempts"]),
            }
            for row in rows
        ],
    }


def teacher_view(row, *, classes=None, tasks=None):
    classes = list(classes if classes is not None else row.get("teaching_classes") or [])
    warning = _attention(tasks if tasks is not None else row.get("attention_tasks"))
    warning["teachingClasses"] = [{"id": str(item["id"]), "name": item["name"]} for item in classes]
    warning["teachingClassCount"] = len(classes)
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "loginName": row["login_name"],
        "status": row["status"],
        "isAdmin": bool(row["is_admin"]),
        "updatedAt": timestamp(row["updated_at"]),
        **warning,
    }


def _removes_active_admin(before, *, status, is_admin):
    was = before["is_admin"] and before["status"] == "active"
    stays = is_admin and status == "active"
    return was and not stays


class AdminAccountService:
    def __init__(self, auth):
        self.auth = auth

    def list_teachers(self, raw, filters):
        with self.auth.authorized(raw, teacher=True, admin=True) as (conn, _, _):
            total, rows = repository.list_teachers(conn, filters)
            return {
                "items": [teacher_view(row) for row in rows],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
            }

    def create_teacher(self, raw, csrf, model):
        try:
            with self.auth.authorized(
                raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
            ) as (conn, actor, _):
                row = repository.insert_teacher(
                    conn,
                    model.name,
                    model.loginName,
                    hash_password(model.initialPassword),
                    model.isAdmin,
                )
                write_audit(
                    conn,
                    actor["id"],
                    "teacher.create",
                    "teacher",
                    row["id"],
                    {"loginName": row["login_name"], "isAdmin": bool(row["is_admin"])},
                )
                return teacher_view(row, classes=[], tasks=[])
        except UniqueViolation as error:
            raise unique_error(error) from None

    def update_teacher(self, raw, csrf, teacher_id, model):
        try:
            with self.auth.authorized(
                raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
            ) as (conn, actor, _):
                before = repository.lock_teacher(conn, teacher_id)
                if before is None:
                    raise ApiError("RESOURCE_NOT_FOUND")
                check_updated(before, model.expectedUpdatedAt)
                name = model.name if "name" in model.model_fields_set else before["name"]
                status = model.status if "status" in model.model_fields_set else before["status"]
                is_admin = (
                    model.isAdmin if "isAdmin" in model.model_fields_set else before["is_admin"]
                )
                if teacher_id == actor["id"] and (
                    status != "active" or not is_admin
                ):
                    raise ApiError("STATE_CONFLICT")
                if _removes_active_admin(before, status=status, is_admin=is_admin) and (
                    repository.other_active_admins(conn, teacher_id) == 0
                ):
                    raise ApiError("STATE_CONFLICT")
                row = repository.update_teacher(
                    conn, teacher_id, name=name, status=status, is_admin=is_admin
                )
                if status == "disabled" and before["status"] != "disabled":
                    auth_repository.revoke_user_sessions(conn, teacher_id, "disabled", utcnow())
                write_audit(
                    conn,
                    actor["id"],
                    "teacher.update",
                    "teacher",
                    teacher_id,
                    {
                        "name": row["name"],
                        "status": row["status"],
                        "isAdmin": bool(row["is_admin"]),
                    },
                )
                return teacher_view(repository.teacher_snapshot(conn, teacher_id))
        except CheckViolation:
            raise ApiError("STATE_CONFLICT") from None

    def reset_password(self, raw, csrf, teacher_id, model):
        with self.auth.authorized(
            raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
        ) as (conn, actor, _):
            teacher = repository.lock_teacher(conn, teacher_id)
            if teacher is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            if verify_password(teacher["password_hash"], model.newPassword):
                raise ApiError(
                    "VALIDATION_ERROR",
                    fields=[
                        {
                            "field": "newPassword",
                            "code": "same_password",
                            "message": "新密码不能与当前密码相同",
                        }
                    ],
                )
            auth_repository.update_password(conn, teacher_id, hash_password(model.newPassword))
            auth_repository.revoke_user_sessions(conn, teacher_id, "password_reset", utcnow())
            write_audit(
                conn,
                actor["id"],
                "teacher.reset_password",
                "teacher",
                teacher_id,
                {"loginName": teacher["login_name"]},
            )
            return {"teacherId": str(teacher_id), "passwordChanged": True, "sessionsRevoked": True}

    def audit_log(self, raw, filters):
        with self.auth.authorized(raw, teacher=True, admin=True) as (conn, _, _):
            total, rows = repository.list_audit(conn, filters)
            return {
                "items": [
                    {
                        "id": str(row["id"]),
                        "actorId": str(row["actor_id"]),
                        "actorName": row["actor_name"],
                        "action": row["action"],
                        "targetType": row["target_type"],
                        "targetId": None if row["target_id"] is None else str(row["target_id"]),
                        "detail": row["detail"],
                        "createdAt": timestamp(row["created_at"]),
                    }
                    for row in rows
                ],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
            }
