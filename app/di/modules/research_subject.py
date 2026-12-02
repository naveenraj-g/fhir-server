from dependency_injector import containers, providers

from app.repository.research_subject import ResearchSubjectRepository
from app.services.research_subject import ResearchSubjectService


class ResearchSubjectContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    research_subject_repository = providers.Factory(
        ResearchSubjectRepository,
        session_factory=core.database.provided.session,
    )

    research_subject_service = providers.Factory(
        ResearchSubjectService,
        repository=research_subject_repository,
    )
