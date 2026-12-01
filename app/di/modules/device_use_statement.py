from dependency_injector import containers, providers

from app.repository.device_use_statement import DeviceUseStatementRepository
from app.services.device_use_statement import DeviceUseStatementService


class DeviceUseStatementContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    device_use_statement_repository = providers.Factory(
        DeviceUseStatementRepository,
        session_factory=core.database.provided.session,
    )

    device_use_statement_service = providers.Factory(
        DeviceUseStatementService,
        repository=device_use_statement_repository,
    )
