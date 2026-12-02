from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/linkages", tags=["Linkages"])
router.include_router(core.router)
