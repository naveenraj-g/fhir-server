from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.subscription import SubscriptionService


@inject
def get_subscription_service(
    service: SubscriptionService = Depends(
        Provide[Container.subscription.subscription_service]
    ),
) -> SubscriptionService:
    return service
