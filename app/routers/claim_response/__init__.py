from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/claim-responses", tags=["ClaimResponses"])
router.include_router(core.router)
