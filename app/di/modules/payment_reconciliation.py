from dependency_injector import containers, providers

from app.repository.payment_reconciliation import PaymentReconciliationRepository
from app.services.payment_reconciliation import PaymentReconciliationService


class PaymentReconciliationContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    payment_reconciliation_repository = providers.Factory(
        PaymentReconciliationRepository,
        session_factory=core.database.provided.session,
    )

    payment_reconciliation_service = providers.Factory(
        PaymentReconciliationService,
        repository=payment_reconciliation_repository,
    )
