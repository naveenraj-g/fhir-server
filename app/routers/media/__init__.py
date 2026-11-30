from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/media", tags=["Media"])
router.include_router(core.router)
