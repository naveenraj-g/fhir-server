from dependency_injector import containers, providers

from app.repository.adverse_event import AdverseEventRepository
from app.services.adverse_event import AdverseEventService


class AdverseEventContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    adverse_event_repository = providers.Factory(
        AdverseEventRepository,
        session_factory=core.database.provided.session,
    )

    adverse_event_service = providers.Factory(
        AdverseEventService,
        repository=adverse_event_repository,
    )
