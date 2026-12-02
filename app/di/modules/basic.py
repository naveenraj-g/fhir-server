from dependency_injector import containers, providers

from app.repository.basic import BasicRepository
from app.services.basic import BasicService


class BasicContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    basic_repository = providers.Factory(
        BasicRepository,
        session_factory=core.database.provided.session,
    )

    basic_service = providers.Factory(
        BasicService,
        repository=basic_repository,
    )
