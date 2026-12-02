from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/libraries", tags=["Libraries"])
router.include_router(core.router)
