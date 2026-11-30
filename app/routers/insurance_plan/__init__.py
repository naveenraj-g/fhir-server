from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/insurance-plans", tags=["InsurancePlans"])
router.include_router(core.router)
