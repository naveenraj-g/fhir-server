from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/substances", tags=["Substances"])
router.include_router(core.router)
