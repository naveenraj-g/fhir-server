from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/research-studies", tags=["ResearchStudies"])
router.include_router(core.router)
