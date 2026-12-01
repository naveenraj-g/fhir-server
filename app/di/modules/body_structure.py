from dependency_injector import containers, providers

from app.repository.body_structure import BodyStructureRepository
from app.services.body_structure import BodyStructureService


class BodyStructureContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    body_structure_repository = providers.Factory(
        BodyStructureRepository,
        session_factory=core.database.provided.session,
    )

    body_structure_service = providers.Factory(
        BodyStructureService,
        repository=body_structure_repository,
    )
