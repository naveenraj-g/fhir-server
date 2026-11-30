from dependency_injector import containers, providers

from app.repository.imaging_study import ImagingStudyRepository
from app.services.imaging_study import ImagingStudyService


class ImagingStudyContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    imaging_study_repository = providers.Factory(
        ImagingStudyRepository,
        session_factory=core.database.provided.session,
    )

    imaging_study_service = providers.Factory(
        ImagingStudyService,
        repository=imaging_study_repository,
    )
