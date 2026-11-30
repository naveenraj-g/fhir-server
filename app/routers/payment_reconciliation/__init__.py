from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/payment-reconciliations", tags=["PaymentReconciliations"])
router.include_router(core.router)
