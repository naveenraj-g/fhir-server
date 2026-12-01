from dependency_injector import containers, providers

from app.repository.device_metric import DeviceMetricRepository
from app.services.device_metric import DeviceMetricService


class DeviceMetricContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    device_metric_repository = providers.Factory(
        DeviceMetricRepository,
        session_factory=core.database.provided.session,
    )

    device_metric_service = providers.Factory(
        DeviceMetricService,
        repository=device_metric_repository,
    )
