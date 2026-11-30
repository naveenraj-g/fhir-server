from dependency_injector import containers, providers

from app.repository.invoice import InvoiceRepository
from app.services.invoice import InvoiceService


class InvoiceContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    invoice_repository = providers.Factory(
        InvoiceRepository,
        session_factory=core.database.provided.session,
    )

    invoice_service = providers.Factory(
        InvoiceService,
        repository=invoice_repository,
    )
