from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.device_metric import DeviceMetricService


@inject
def get_device_metric_service(
    service: DeviceMetricService = Depends(
        Provide[Container.device_metric.device_metric_service]
    ),
) -> DeviceMetricService:
    return service
