from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/imaging-studies", tags=["ImagingStudies"])
router.include_router(core.router)
