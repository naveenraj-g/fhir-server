from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/device-use-statements", tags=["DeviceUseStatements"])
router.include_router(core.router)
