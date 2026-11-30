from dependency_injector import containers, providers

from app.repository.explanation_of_benefit import ExplanationOfBenefitRepository
from app.services.explanation_of_benefit import ExplanationOfBenefitService


class ExplanationOfBenefitContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    explanation_of_benefit_repository = providers.Factory(
        ExplanationOfBenefitRepository,
        session_factory=core.database.provided.session,
    )

    explanation_of_benefit_service = providers.Factory(
        ExplanationOfBenefitService,
        repository=explanation_of_benefit_repository,
    )
