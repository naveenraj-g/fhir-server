from fastapi import APIRouter

from . import core

router = APIRouter(
    prefix="/organization-affiliations", tags=["OrganizationAffiliations"]
)
router.include_router(core.router)
