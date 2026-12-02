from dependency_injector import containers, providers

from app.repository.research_study import ResearchStudyRepository
from app.services.research_study import ResearchStudyService


class ResearchStudyContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    research_study_repository = providers.Factory(
        ResearchStudyRepository,
        session_factory=core.database.provided.session,
    )

    research_study_service = providers.Factory(
        ResearchStudyService,
        repository=research_study_repository,
    )
