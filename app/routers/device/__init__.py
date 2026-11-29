from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/devices", tags=["Devices"])
router.include_router(core.router)
