from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.claim import ClaimService


@inject
def get_claim_service(
    service: ClaimService = Depends(Provide[Container.claim.claim_service]),
) -> ClaimService:
    return service
