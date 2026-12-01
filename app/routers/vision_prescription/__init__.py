from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/vision-prescriptions", tags=["VisionPrescriptions"])
router.include_router(core.router)
