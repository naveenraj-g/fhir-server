from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/message-headers", tags=["MessageHeaders"])
router.include_router(core.router)
