from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/provenances", tags=["Provenances"])
router.include_router(core.router)
