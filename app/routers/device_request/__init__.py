from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/device-requests", tags=["DeviceRequests"])
router.include_router(core.router)
