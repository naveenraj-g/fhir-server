from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.coverage_eligibility_response import (
    CoverageEligibilityResponseService,
)


@inject
def get_coverage_eligibility_response_service(
    service: CoverageEligibilityResponseService = Depends(
        Provide[
            Container.coverage_eligibility_response.coverage_eligibility_response_service
        ]
    ),
) -> CoverageEligibilityResponseService:
    return service
