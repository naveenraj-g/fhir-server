from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/persons", tags=["Persons"])
router.include_router(core.router)
