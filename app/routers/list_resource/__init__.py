from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/lists", tags=["Lists"])
router.include_router(core.router)
