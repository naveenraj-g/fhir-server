from fastapi import APIRouter

from . import core

router = APIRouter(
    prefix="/coverage-eligibility-responses", tags=["CoverageEligibilityResponses"]
)
router.include_router(core.router)
