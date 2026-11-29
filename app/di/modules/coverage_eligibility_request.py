from dependency_injector import containers, providers

from app.repository.coverage_eligibility_request import (
    CoverageEligibilityRequestRepository,
)
from app.services.coverage_eligibility_request import CoverageEligibilityRequestService


class CoverageEligibilityRequestContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    coverage_eligibility_request_repository = providers.Factory(
        CoverageEligibilityRequestRepository,
        session_factory=core.database.provided.session,
    )

    coverage_eligibility_request_service = providers.Factory(
        CoverageEligibilityRequestService,
        repository=coverage_eligibility_request_repository,
    )
