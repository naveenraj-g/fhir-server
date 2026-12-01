from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/device-metrics", tags=["DeviceMetrics"])
router.include_router(core.router)
