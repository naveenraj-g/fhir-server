from dependency_injector import containers, providers

from app.repository.device import DeviceRepository
from app.services.device import DeviceService


class DeviceContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    device_repository = providers.Factory(
        DeviceRepository,
        session_factory=core.database.provided.session,
    )

    device_service = providers.Factory(
        DeviceService,
        repository=device_repository,
    )
