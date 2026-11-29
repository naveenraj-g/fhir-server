from dependency_injector import containers, providers

from app.repository.list_resource import ListRepository
from app.services.list_resource import ListService


class ListContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    list_resource_repository = providers.Factory(
        ListRepository,
        session_factory=core.database.provided.session,
    )

    list_resource_service = providers.Factory(
        ListService,
        repository=list_resource_repository,
    )
