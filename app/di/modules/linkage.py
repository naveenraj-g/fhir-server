from dependency_injector import containers, providers

from app.repository.linkage import LinkageRepository
from app.services.linkage import LinkageService


class LinkageContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    linkage_repository = providers.Factory(
        LinkageRepository,
        session_factory=core.database.provided.session,
    )

    linkage_service = providers.Factory(
        LinkageService,
        repository=linkage_repository,
    )
