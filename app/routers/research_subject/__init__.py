from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/research-subjects", tags=["ResearchSubjects"])
router.include_router(core.router)
