from dependency_injector import containers, providers

from app.repository.request_group import RequestGroupRepository
from app.services.request_group import RequestGroupService


class RequestGroupContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    request_group_repository = providers.Factory(
        RequestGroupRepository,
        session_factory=core.database.provided.session,
    )

    request_group_service = providers.Factory(
        RequestGroupService,
        repository=request_group_repository,
    )
