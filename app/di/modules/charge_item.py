from dependency_injector import containers, providers

from app.repository.charge_item import ChargeItemRepository
from app.services.charge_item import ChargeItemService


class ChargeItemContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    charge_item_repository = providers.Factory(
        ChargeItemRepository,
        session_factory=core.database.provided.session,
    )

    charge_item_service = providers.Factory(
        ChargeItemService,
        repository=charge_item_repository,
    )
