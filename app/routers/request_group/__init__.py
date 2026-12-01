from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/request-groups", tags=["RequestGroups"])
router.include_router(core.router)
