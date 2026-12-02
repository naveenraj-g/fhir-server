from dependency_injector import containers, providers

from app.repository.contract import ContractRepository
from app.services.contract import ContractService


class ContractContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    contract_repository = providers.Factory(
        ContractRepository,
        session_factory=core.database.provided.session,
    )

    contract_service = providers.Factory(
        ContractService,
        repository=contract_repository,
    )
