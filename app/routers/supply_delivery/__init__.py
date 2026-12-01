from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/supply-deliveries", tags=["SupplyDeliveries"])
router.include_router(core.router)
