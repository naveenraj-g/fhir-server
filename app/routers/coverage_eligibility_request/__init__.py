from fastapi import APIRouter

from . import core

router = APIRouter(
    prefix="/coverage-eligibility-requests", tags=["CoverageEligibilityRequests"]
)
router.include_router(core.router)
