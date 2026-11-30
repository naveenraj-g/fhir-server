from dependency_injector import containers, providers

from app.repository.media import MediaRepository
from app.services.media import MediaService


class MediaContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    media_repository = providers.Factory(
        MediaRepository,
        session_factory=core.database.provided.session,
    )

    media_service = providers.Factory(
        MediaService,
        repository=media_repository,
    )
