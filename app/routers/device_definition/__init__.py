from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/device-definitions", tags=["DeviceDefinitions"])
router.include_router(core.router)
