from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.organization_affiliation import OrganizationAffiliationService


@inject
def get_organization_affiliation_service(
    service: OrganizationAffiliationService = Depends(
        Provide[Container.organization_affiliation.organization_affiliation_service]
    ),
) -> OrganizationAffiliationService:
    return service
