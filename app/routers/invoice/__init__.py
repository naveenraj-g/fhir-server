from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/invoices", tags=["Invoices"])
router.include_router(core.router)
