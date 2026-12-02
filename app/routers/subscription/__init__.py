from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/subscriptions", tags=["Subscriptions"])
router.include_router(core.router)
