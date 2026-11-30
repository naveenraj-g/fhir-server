from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.payment_notice import PaymentNoticeService


@inject
def get_payment_notice_service(
    service: PaymentNoticeService = Depends(
        Provide[Container.payment_notice.payment_notice_service]
    ),
) -> PaymentNoticeService:
    return service
