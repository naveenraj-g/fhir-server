from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.coverage_eligibility_request import CoverageEligibilityRequestService


@inject
def get_coverage_eligibility_request_service(
    service: CoverageEligibilityRequestService = Depends(
        Provide[
            Container.coverage_eligibility_request.coverage_eligibility_request_service
        ]
    ),
) -> CoverageEligibilityRequestService:
    return service
