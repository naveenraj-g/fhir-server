from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/charge-item-definitions", tags=["ChargeItemDefinitions"])
router.include_router(core.router)
