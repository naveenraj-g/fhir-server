from dependency_injector import containers, providers

from app.repository.coverage_eligibility_response import (
    CoverageEligibilityResponseRepository,
)
from app.services.coverage_eligibility_response import (
    CoverageEligibilityResponseService,
)


class CoverageEligibilityResponseContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    coverage_eligibility_response_repository = providers.Factory(
        CoverageEligibilityResponseRepository,
        session_factory=core.database.provided.session,
    )

    coverage_eligibility_response_service = providers.Factory(
        CoverageEligibilityResponseService,
        repository=coverage_eligibility_response_repository,
    )
