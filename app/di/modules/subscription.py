from dependency_injector import containers, providers

from app.repository.subscription import SubscriptionRepository
from app.services.subscription import SubscriptionService


class SubscriptionContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    subscription_repository = providers.Factory(
        SubscriptionRepository,
        session_factory=core.database.provided.session,
    )

    subscription_service = providers.Factory(
        SubscriptionService,
        repository=subscription_repository,
    )
