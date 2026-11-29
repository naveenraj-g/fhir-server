from dependency_injector import containers, providers

from app.repository.composition import CompositionRepository
from app.services.composition import CompositionService


class CompositionContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    composition_repository = providers.Factory(
        CompositionRepository,
        session_factory=core.database.provided.session,
    )

    composition_service = providers.Factory(
        CompositionService,
        repository=composition_repository,
    )
