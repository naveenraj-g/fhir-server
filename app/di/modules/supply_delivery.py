from dependency_injector import containers, providers

from app.repository.supply_delivery import SupplyDeliveryRepository
from app.services.supply_delivery import SupplyDeliveryService


class SupplyDeliveryContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    supply_delivery_repository = providers.Factory(
        SupplyDeliveryRepository,
        session_factory=core.database.provided.session,
    )

    supply_delivery_service = providers.Factory(
        SupplyDeliveryService,
        repository=supply_delivery_repository,
    )
