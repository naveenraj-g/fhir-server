from dependency_injector import containers, providers

from app.repository.payment_notice import PaymentNoticeRepository
from app.services.payment_notice import PaymentNoticeService


class PaymentNoticeContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    payment_notice_repository = providers.Factory(
        PaymentNoticeRepository,
        session_factory=core.database.provided.session,
    )

    payment_notice_service = providers.Factory(
        PaymentNoticeService,
        repository=payment_notice_repository,
    )
