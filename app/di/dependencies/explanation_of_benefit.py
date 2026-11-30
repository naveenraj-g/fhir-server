from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.explanation_of_benefit import ExplanationOfBenefitService


@inject
def get_explanation_of_benefit_service(
    service: ExplanationOfBenefitService = Depends(
        Provide[Container.explanation_of_benefit.explanation_of_benefit_service]
    ),
) -> ExplanationOfBenefitService:
    return service
