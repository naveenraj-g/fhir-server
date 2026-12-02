from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/basics", tags=["Basics"])
router.include_router(core.router)
