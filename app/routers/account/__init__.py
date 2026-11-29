from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/accounts", tags=["Accounts"])
router.include_router(core.router)
