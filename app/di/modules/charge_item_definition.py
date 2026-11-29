from dependency_injector import containers, providers

from app.repository.charge_item_definition import ChargeItemDefinitionRepository
from app.services.charge_item_definition import ChargeItemDefinitionService


class ChargeItemDefinitionContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    charge_item_definition_repository = providers.Factory(
        ChargeItemDefinitionRepository,
        session_factory=core.database.provided.session,
    )

    charge_item_definition_service = providers.Factory(
        ChargeItemDefinitionService,
        repository=charge_item_definition_repository,
    )
