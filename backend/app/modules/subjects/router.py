"""A82: the fixed subject list used by teacher entry and filter dropdowns."""

from fastapi import APIRouter

from ...subjects import SUBJECTS


def build_router():
    router = APIRouter(prefix="/api/v1/teacher")

    @router.get("/subjects", operation_id="A82")
    def list_subjects():
        return {"subjects": list(SUBJECTS)}

    return router
