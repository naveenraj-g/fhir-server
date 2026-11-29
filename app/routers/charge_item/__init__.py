from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/charge-items", tags=["ChargeItems"])
router.include_router(core.router)
