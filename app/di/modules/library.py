from dependency_injector import containers, providers

from app.repository.library import LibraryRepository
from app.services.library import LibraryService


class LibraryContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    library_repository = providers.Factory(
        LibraryRepository,
        session_factory=core.database.provided.session,
    )

    library_service = providers.Factory(
        LibraryService,
        repository=library_repository,
    )
