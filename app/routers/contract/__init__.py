from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/contracts", tags=["Contracts"])
router.include_router(core.router)
