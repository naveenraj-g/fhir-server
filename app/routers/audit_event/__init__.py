from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/audit-events", tags=["AuditEvents"])
router.include_router(core.router)
