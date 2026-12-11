from psycopg.errors import UniqueViolation

from ...access import is_admin
from ...errors import ApiError
from ..admin_accounts.audit import write_audit
from ..auth.service import timestamp, utcnow
from . import repository
from .policies import check_updated, require_manager, require_visible, unique_error


def class_projection(record, actor, *, detail=False):
    admin = is_admin(actor)
    actions = ["read"]
    if admin and record["status"] == "active":
        actions += ["edit", "archive", "manageRoster", "manageTeachers"]
    if record["is_teaching"] and record["status"] == "active":
        actions.append("publish")
    if record["status"] == "active" and (admin or record["is_teaching"]):
        actions.append("resetStudentPassword")
    result = {
        "id": str(record["id"]),
        "name": record["name"],
        "schoolYear": record["school_year"],
        "gradeLevel": record["grade_level"],
        "classNumber": record["class_number"],
        "managedBy": str(record["managed_by"]),
        "status": record["status"],
        "studentCount": record["student_count"],
        "eligibleStudentCount": record["eligible_student_count"],
        "updatedAt": timestamp(record["updated_at"]),
        "allowedActions": actions,
    }
    if detail:
        result["createdAt"] = timestamp(record["created_at"])
        result["managedByName"] = record["managed_by_name"]
    return result


class ClassService:
    def __init__(self, auth):
        self.auth = auth

    def list(self, raw, filters):
        with self.auth.authorized(raw, teacher=True) as (conn, user, _):
            # The repository uses one SQL snapshot for count, rows and roster metrics.
            total, records = repository.list_visible(conn, user, filters)
            return {
                "items": [class_projection(record, user) for record in records],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
            }

    @staticmethod
    def _detail(conn, class_id, actor):
        return class_projection(
            repository.detail_record(conn, class_id, actor["id"], utcnow()), actor, detail=True
        )

    def read(self, raw, class_id):
        with self.auth.authorized(raw, teacher=True) as (conn, user, _):
            classroom = repository.detail_record(conn, class_id, user["id"], utcnow())
            require_visible(conn, classroom, user, utcnow())
            return class_projection(classroom, user, detail=True)

    def create(self, raw, csrf, model):
        try:
            with self.auth.authorized(
                raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
            ) as (conn, user, _):
                classroom = repository.create_class(conn, model, user["id"])
                write_audit(
                    conn,
                    user["id"],
                    "class.create",
                    "class",
                    classroom["id"],
                    {"name": classroom["name"]},
                )
                return self._detail(conn, classroom["id"], user)
        except UniqueViolation as error:
            raise unique_error(error) from None

    def rename(self, raw, csrf, class_id, model):
        with self.auth.authorized(
            raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
        ) as (conn, user, _):
            classroom = repository.lock_classes(conn, [class_id]).get(class_id)
            require_manager(conn, classroom, user, utcnow())
            check_updated(classroom, model.expectedUpdatedAt)
            if classroom["name"] != model.name:
                repository.rename_class(conn, class_id, model.name)
                write_audit(
                    conn,
                    user["id"],
                    "class.rename",
                    "class",
                    class_id,
                    {"name": model.name},
                )
            return self._detail(conn, class_id, user)

    def archive(self, raw, csrf, class_id, model):
        with self.auth.authorized(
            raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
        ) as (conn, user, _):
            classroom = repository.lock_classes(conn, [class_id]).get(class_id)
            require_manager(conn, classroom, user, utcnow(), active=False)
            check_updated(classroom, model.expectedUpdatedAt)
            if classroom["status"] != "archived":
                if repository.has_unended_students(conn, class_id):
                    raise ApiError("CLASS_HAS_ACTIVE_STUDENTS")
                repository.archive_class(conn, class_id)
                write_audit(conn, user["id"], "class.archive", "class", class_id, {})
            return self._detail(conn, class_id, user)

    @staticmethod
    def _teachers(conn, classroom, actor):
        members = repository.teacher_memberships(conn, classroom["id"], utcnow())
        return {
            "classId": str(classroom["id"]),
            "teachers": [
                {
                    "membershipId": str(member["id"]),
                    "teacherId": str(member["user_id"]),
                    "name": member["name"],
                    "subject": member["subject"],
                    "joinedAt": timestamp(member["joined_at"]),
                }
                for member in members
            ],
            "classUpdatedAt": timestamp(classroom["updated_at"]),
            "canManage": is_admin(actor) and classroom["status"] == "active",
        }

    def teachers(self, raw, class_id):
        with self.auth.authorized(raw, teacher=True) as (conn, user, _):
            classroom = repository.find_class(conn, class_id)
            require_visible(conn, classroom, user, utcnow())
            return self._teachers(conn, classroom, user)

    def candidates(self, raw, class_id, filters):
        with self.auth.authorized(raw, teacher=True, admin=True) as (conn, user, _):
            classroom = repository.find_class(conn, class_id)
            require_manager(conn, classroom, user, utcnow(), active=False)
            total, records = repository.teacher_candidates(conn, filters)
            return {
                "items": [{"id": str(record["id"]), "name": record["name"]} for record in records],
                "page": filters.page,
                "pageSize": filters.pageSize,
                "total": total,
            }

    def save_teachers(self, raw, csrf, class_id, model):
        try:
            with self.auth.authorized(
                raw, csrf, check_write=True, teacher=True, admin=True, management_write=True
            ) as (conn, user, _):
                classroom = repository.lock_classes(conn, [class_id]).get(class_id)
                require_manager(conn, classroom, user, utcnow())
                check_updated(classroom, model.expectedUpdatedAt)
                target_ids = {item.teacherId for item in model.teachers}
                teachers = repository.lock_teachers(conn, target_ids)
                if len(teachers) != len(target_ids) or any(
                    row["role"] != "teacher" or row["status"] != "active" for row in teachers
                ):
                    raise ApiError("SCOPE_CONFLICT")
                now = utcnow()
                members = repository.teacher_memberships(conn, class_id, now, lock=True)
                existing = {(member["user_id"], member["subject"]): member for member in members}
                requested = {(item.teacherId, item.subject) for item in model.teachers}
                if set(existing) != requested:
                    for key in sorted(set(existing) - requested):
                        repository.end_teacher_membership(conn, existing[key]["id"], now)
                    for teacher_id, subject in sorted(requested - set(existing)):
                        repository.create_teacher_membership(
                            conn, class_id, teacher_id, subject, now
                        )
                    classroom = repository.touch_classes(conn, [class_id])[class_id]
                    write_audit(
                        conn,
                        user["id"],
                        "class.teachers",
                        "class",
                        class_id,
                        {
                            "teachers": [
                                {"teacherId": str(teacher_id), "subject": subject}
                                for teacher_id, subject in sorted(requested)
                            ]
                        },
                    )
                return self._teachers(conn, classroom, user)
        except UniqueViolation as error:
            raise unique_error(error) from None
