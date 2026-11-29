from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/claims", tags=["Claims"])
router.include_router(core.router)
