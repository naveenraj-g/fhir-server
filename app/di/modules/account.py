from dependency_injector import containers, providers

from app.repository.account import AccountRepository
from app.services.account import AccountService


class AccountContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    account_repository = providers.Factory(
        AccountRepository,
        session_factory=core.database.provided.session,
    )

    account_service = providers.Factory(
        AccountService,
        repository=account_repository,
    )
