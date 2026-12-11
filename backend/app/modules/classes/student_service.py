"""Roster workflows: actor authority, current affiliation and all-or-nothing changes."""

from psycopg.errors import UniqueViolation

from ...access import is_admin
from ...errors import ApiError
from ...security import hash_password, verify_password
from ..admin_accounts.audit import write_audit
from ..auth import repository as auth_repository
from ..auth.service import timestamp, utcnow
from . import repository as class_repository
from . import student_repository as repository
from .policies import check_updated, require_manager, require_visible, unique_error


def student_projection(student, membership, *, can_manage, can_reset_password=None):
    result = {
        "id": str(student["id"]),
        "name": student["name"],
        "identityNumber": student["identity_number"],
        "status": student["status"],
        "classId": str(membership["class_id"]),
        "canManage": can_manage,
        "canResetPassword": can_manage if can_reset_password is None else can_reset_password,
    }
    if can_reset_password and not can_manage:
        result["loginName"] = student["login_name"]
    if can_manage:
        result.update(
            membershipId=str(membership["id"]),
            joinedAt=timestamp(membership["joined_at"]),
            loginName=student["login_name"],
            updatedAt=timestamp(student["updated_at"]),
        )
    return result


def change_result(
    student_id, source, source_class, *, target=None, target_class=None, replayed=False
):
    return {
        "studentId": str(student_id),
        "previousMembershipId": None if replayed else str(source["id"]),
        "endedAt": None if replayed else timestamp(source["left_at"]),
        "currentClassId": None if target is None else str(target["class_id"]),
        "currentMembershipId": None if target is None else str(target["id"]),
        "sourceClassUpdatedAt": timestamp(source_class["updated_at"]),
        "targetClassUpdatedAt": None
        if target_class is None
        else timestamp(target_class["updated_at"]),
        "replayed": replayed,
    }


class StudentService:
    def __init__(self, auth):
        self.auth = auth

    @staticmethod
    def _precheck_owner(conn, actor, class_id):
        classroom = class_repository.find_class(conn, class_id)
        return require_manager(conn, classroom, actor, utcnow())

    @staticmethod
    def _unique_current(conn, student_id, now, *, lock=False):
        current = repository.current_memberships(conn, student_id, now, lock=lock)
        if len(current) != 1:
            raise ApiError("SCOPE_CONFLICT")
        return current[0]

    def _managed_student(self, conn, actor, class_id, student_id, *, source_id=None):
        # The outer authorized transaction already owns the common management mutex.
        # Reject unrelated classes before taking a lock on the requested student.
        self._precheck_owner(conn, actor, class_id)
        student = repository.find_student(conn, student_id, lock=True)
        if student is None:
            raise ApiError("RESOURCE_NOT_FOUND")
        classroom = class_repository.lock_classes(conn, [class_id]).get(class_id)
        now = utcnow()
        require_manager(conn, classroom, actor, now)
        if source_id is not None:
            source = repository.find_membership(conn, source_id, student_id)
            if (
                source is None
                or source["class_id"] != class_id
                or source["left_at"] is not None
                or source["joined_at"] > now
            ):
                raise ApiError("MEMBERSHIP_CONFLICT")
        current = repository.current_memberships(conn, student_id, now, lock=True)
        belongs = [row for row in current if row["class_id"] == class_id]
        if not belongs:
            raise ApiError("RESOURCE_NOT_FOUND")
        if len(current) != 1:
            raise ApiError("SCOPE_CONFLICT")
        return student, classroom, current[0]

    def list(self, raw, class_id, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            classroom = class_repository.find_class(conn, class_id)
            now = utcnow()
            require_visible(conn, classroom, actor, now)
            total, records = repository.list_students(conn, class_id, filters, now)
            managing = is_admin(actor) and classroom["status"] == "active"
            resetting = classroom["status"] == "active" and (
                managing or class_repository.is_teaching(conn, class_id, actor["id"], now)
            )
            return {
                "items": [
                    {
                        "id": str(record["id"]),
                        "name": record["name"],
                        "identityNumber": record["identity_number"],
                        "status": record["status"],
                        "classId": str(record["class_id"]),
                        "canManage": managing and record["current_count"] == 1,
                        "canResetPassword": resetting and record["current_count"] == 1,
                    }
                    for record in records
                ],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
            }

    def read(self, raw, class_id, student_id):
        with self.auth.authorized(raw, teacher=True) as (conn, actor, _):
            now = utcnow()
            classroom = class_repository.find_class(conn, class_id)
            require_visible(conn, classroom, actor, now)
            student = repository.student_in_class(conn, class_id, student_id, now)
            if student is None:
                raise ApiError("RESOURCE_NOT_FOUND")
            current = repository.current_memberships(conn, student_id, now)
            current_here = (
                len(current) == 1 and current[0]["id"] == student["membership_id"]
            )
            can_manage = (
                is_admin(actor) and classroom["status"] == "active" and current_here
            )
            can_reset = classroom["status"] == "active" and current_here and (
                is_admin(actor) or class_repository.is_teaching(conn, class_id, actor["id"], now)
            )
            membership = {
                "id": student["membership_id"],
                "class_id": class_id,
                "joined_at": student["joined_at"],
            }
            return student_projection(
                student, membership, can_manage=can_manage, can_reset_password=can_reset
            )

    def create(self, raw, csrf, class_id, model):
        try:
            with self.auth.authorized(
                raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
            ) as (conn, actor, _):
                classroom = class_repository.lock_classes(conn, [class_id]).get(class_id)
                require_manager(conn, classroom, actor, utcnow())
                student = repository.create_student(
                    conn, model, hash_password(model.initialPassword)
                )
                membership = repository.create_membership(conn, class_id, student["id"], utcnow())
                class_repository.touch_classes(conn, [class_id])
                write_audit(
                    conn,
                    actor["id"],
                    "student.create",
                    "student",
                    student["id"],
                    {"classId": str(class_id), "loginName": student["login_name"]},
                )
                return student_projection(student, membership, can_manage=True)
        except UniqueViolation as error:
            raise unique_error(error) from None

    def update(self, raw, csrf, class_id, student_id, model):
        try:
            with self.auth.authorized(
                raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
            ) as (conn, actor, _):
                student, _, membership = self._managed_student(
                    conn, actor, class_id, student_id
                )
                check_updated(student, model.expectedUpdatedAt)
                before = {
                    key: student[key] for key in ("name", "login_name", "identity_number", "status")
                }
                values = dict(before)
                names = {
                    "name": "name",
                    "loginName": "login_name",
                    "identityNumber": "identity_number",
                    "status": "status",
                }
                for field in model.model_fields_set - {"expectedUpdatedAt"}:
                    values[names[field]] = getattr(model, field)
                if any(values[key] != student[key] for key in values):
                    student = repository.update_student(conn, student_id, values)
                if values["status"] == "disabled":
                    auth_repository.revoke_user_sessions(conn, student_id, "disabled", utcnow())
                if any(values[key] != before[key] for key in values):
                    write_audit(
                        conn,
                        actor["id"],
                        "student.disable" if values["status"] == "disabled" else "student.update",
                        "student",
                        student_id,
                        {"classId": str(class_id), "status": values["status"]},
                    )
                return student_projection(student, membership, can_manage=True)
        except UniqueViolation as error:
            raise unique_error(error) from None

    def _reset_target(self, conn, actor, class_id, student_id):
        classroom = class_repository.find_class(conn, class_id)
        now = utcnow()
        require_visible(conn, classroom, actor, now)
        if classroom["status"] != "active":
            raise ApiError("STATE_CONFLICT")
        teaching = class_repository.is_teaching(conn, class_id, actor["id"], now)
        if not is_admin(actor) and not teaching:
            raise ApiError("RESOURCE_NOT_FOUND")
        student = repository.find_student(conn, student_id, lock=True)
        if student is None:
            raise ApiError("RESOURCE_NOT_FOUND")
        classroom = class_repository.lock_classes(conn, [class_id]).get(class_id)
        now = utcnow()
        require_visible(conn, classroom, actor, now)
        if classroom["status"] != "active":
            raise ApiError("STATE_CONFLICT")
        current = repository.current_memberships(conn, student_id, now, lock=True)
        belongs = [row for row in current if row["class_id"] == class_id]
        if not belongs:
            raise ApiError("RESOURCE_NOT_FOUND")
        if len(current) != 1:
            raise ApiError("SCOPE_CONFLICT")
        return student

    def reset_password(self, raw, csrf, class_id, student_id, model):
        with self.auth.authorized(
            raw, csrf, check_write=True, teacher=True, management_write=True
        ) as (conn, actor, _):
            student = self._reset_target(conn, actor, class_id, student_id)
            if verify_password(student["password_hash"], model.newPassword):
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
            auth_repository.update_password(conn, student_id, hash_password(model.newPassword))
            auth_repository.revoke_user_sessions(conn, student_id, "password_reset", utcnow())
            write_audit(
                conn,
                actor["id"],
                "student.reset_password",
                "student",
                student_id,
                {"classId": str(class_id)},
            )
            return {"studentId": str(student_id), "passwordChanged": True, "sessionsRevoked": True}

    def leave(self, raw, csrf, class_id, student_id, model):
        with self.auth.authorized(
            raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
        ) as (conn, actor, _):
            _, _, membership = self._managed_student(
                conn, actor, class_id, student_id, source_id=model.sourceMembershipId
            )
            if membership["id"] != model.sourceMembershipId:
                raise ApiError("MEMBERSHIP_CONFLICT")
            ended = repository.end_membership(conn, membership["id"], utcnow())
            source_class = class_repository.touch_classes(conn, [class_id])[class_id]
            write_audit(
                conn,
                actor["id"],
                "student.leave",
                "student",
                student_id,
                {"classId": str(class_id)},
            )
            return change_result(student_id, ended, source_class)

    def transfer(self, raw, csrf, class_id, student_id, model):
        try:
            with self.auth.authorized(
                raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
            ) as (conn, actor, _):
                self._precheck_owner(conn, actor, class_id)
                student = repository.find_student(conn, student_id, lock=True)
                if student is None:
                    raise ApiError("RESOURCE_NOT_FOUND")
                classes = class_repository.lock_classes(conn, [class_id, model.targetClassId])
                now = utcnow()
                source_class = require_manager(conn, classes.get(class_id), actor, now)
                target_class = require_manager(
                    conn, classes.get(model.targetClassId), actor, now
                )
                if (
                    class_id == model.targetClassId
                    or source_class["school_year"] != target_class["school_year"]
                ):
                    raise ApiError("SCOPE_CONFLICT")
                original = repository.find_membership(conn, model.sourceMembershipId, student_id)
                if (
                    original is None
                    or original["class_id"] != class_id
                    or original["left_at"] is not None
                    or original["joined_at"] > now
                ):
                    raise ApiError("MEMBERSHIP_CONFLICT")
                membership = self._unique_current(conn, student_id, now, lock=True)
                if (
                    membership["id"] != model.sourceMembershipId
                    or membership["class_id"] != class_id
                ):
                    raise ApiError("MEMBERSHIP_CONFLICT")
                if repository.has_future_membership(conn, student_id, now):
                    raise ApiError("SCOPE_CONFLICT")
                ended = repository.end_membership(conn, membership["id"], now)
                target = repository.create_membership(conn, model.targetClassId, student_id, now)
                touched = class_repository.touch_classes(conn, [class_id, model.targetClassId])
                write_audit(
                    conn,
                    actor["id"],
                    "student.transfer",
                    "student",
                    student_id,
                    {
                        "classId": str(class_id),
                        "targetClassId": str(model.targetClassId),
                    },
                )
                return change_result(
                    student_id,
                    ended,
                    touched[class_id],
                    target=target,
                    target_class=touched[model.targetClassId],
                )
        except UniqueViolation as error:
            raise unique_error(error) from None

    def join(self, raw, csrf, class_id, model):
        try:
            with self.auth.authorized(
                raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
            ) as (conn, actor, _):
                self._precheck_owner(conn, actor, class_id)
                student = repository.find_student(conn, model.studentId, lock=True)
                if student is None:
                    raise ApiError("RESOURCE_NOT_FOUND")
                current = self._unique_current(conn, model.studentId, utcnow())
                classes = class_repository.lock_classes(conn, [class_id, current["class_id"]])
                now = utcnow()
                target_class = require_manager(conn, classes.get(class_id), actor, now)
                current = self._unique_current(conn, model.studentId, now, lock=True)
                if current["class_id"] not in classes:
                    raise ApiError("SCOPE_CONFLICT")
                # Validate actual current authority before consulting the caller's historical source.
                source_class = require_manager(conn, classes[current["class_id"]], actor, now)
                original = repository.find_membership(
                    conn, model.sourceMembershipId, model.studentId
                )
                if original is None:
                    raise ApiError("MEMBERSHIP_CONFLICT")
                if current["class_id"] == class_id:
                    return change_result(
                        model.studentId,
                        current,
                        target_class,
                        target=current,
                        target_class=target_class,
                        replayed=True,
                    )
                if original["id"] != current["id"]:
                    raise ApiError("MEMBERSHIP_CONFLICT")
                if target_class["school_year"] <= source_class["school_year"]:
                    raise ApiError("SCOPE_CONFLICT")
                if repository.has_future_membership(conn, model.studentId, now):
                    raise ApiError("SCOPE_CONFLICT")
                ended = repository.end_membership(conn, current["id"], now)
                target = repository.create_membership(conn, class_id, model.studentId, now)
                touched = class_repository.touch_classes(conn, [source_class["id"], class_id])
                write_audit(
                    conn,
                    actor["id"],
                    "student.join",
                    "student",
                    model.studentId,
                    {
                        "classId": str(class_id),
                        "sourceClassId": str(source_class["id"]),
                    },
                )
                return change_result(
                    model.studentId,
                    ended,
                    touched[source_class["id"]],
                    target=target,
                    target_class=touched[class_id],
                )
        except UniqueViolation as error:
            raise unique_error(error) from None
