from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.contract import ContractService


@inject
def get_contract_service(
    service: ContractService = Depends(Provide[Container.contract.contract_service]),
) -> ContractService:
    return service
