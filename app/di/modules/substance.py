from dependency_injector import containers, providers

from app.repository.substance import SubstanceRepository
from app.services.substance import SubstanceService


class SubstanceContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    substance_repository = providers.Factory(
        SubstanceRepository,
        session_factory=core.database.provided.session,
    )

    substance_service = providers.Factory(
        SubstanceService,
        repository=substance_repository,
    )
