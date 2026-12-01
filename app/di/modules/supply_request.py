from dependency_injector import containers, providers

from app.repository.supply_request import SupplyRequestRepository
from app.services.supply_request import SupplyRequestService


class SupplyRequestContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    supply_request_repository = providers.Factory(
        SupplyRequestRepository,
        session_factory=core.database.provided.session,
    )

    supply_request_service = providers.Factory(
        SupplyRequestService,
        repository=supply_request_repository,
    )
