from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/compositions", tags=["Compositions"])
router.include_router(core.router)
