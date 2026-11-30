from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.invoice import InvoiceService


@inject
def get_invoice_service(
    service: InvoiceService = Depends(Provide[Container.invoice.invoice_service]),
) -> InvoiceService:
    return service
