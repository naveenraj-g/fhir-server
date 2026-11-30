from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/payment-notices", tags=["PaymentNotices"])
router.include_router(core.router)
