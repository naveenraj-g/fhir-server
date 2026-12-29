from dependency_injector import containers, providers

from app.repository.device_definition import DeviceDefinitionRepository
from app.services.device_definition import DeviceDefinitionService


class DeviceDefinitionContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    device_definition_repository = providers.Factory(
        DeviceDefinitionRepository,
        session_factory=core.database.provided.session,
    )

    device_definition_service = providers.Factory(
        DeviceDefinitionService,
        repository=device_definition_repository,
    )
