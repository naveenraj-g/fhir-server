from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/explanation-of-benefits", tags=["ExplanationOfBenefits"])
router.include_router(core.router)
