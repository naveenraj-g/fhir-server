from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/body-structures", tags=["BodyStructures"])
router.include_router(core.router)
