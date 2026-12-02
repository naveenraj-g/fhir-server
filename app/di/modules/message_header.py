from dependency_injector import containers, providers

from app.repository.message_header import MessageHeaderRepository
from app.services.message_header import MessageHeaderService


class MessageHeaderContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    message_header_repository = providers.Factory(
        MessageHeaderRepository,
        session_factory=core.database.provided.session,
    )

    message_header_service = providers.Factory(
        MessageHeaderService,
        repository=message_header_repository,
    )
