from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/adverse-events", tags=["AdverseEvents"])
router.include_router(core.router)
