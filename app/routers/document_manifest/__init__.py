from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/document-manifests", tags=["DocumentManifests"])
router.include_router(core.router)
