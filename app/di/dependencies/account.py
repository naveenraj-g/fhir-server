from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.account import AccountService


@inject
def get_account_service(
    service: AccountService = Depends(Provide[Container.account.account_service]),
) -> AccountService:
    return service
