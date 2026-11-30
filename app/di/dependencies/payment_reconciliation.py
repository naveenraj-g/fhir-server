from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.payment_reconciliation import PaymentReconciliationService


@inject
def get_payment_reconciliation_service(
    service: PaymentReconciliationService = Depends(
        Provide[Container.payment_reconciliation.payment_reconciliation_service]
    ),
) -> PaymentReconciliationService:
    return service
