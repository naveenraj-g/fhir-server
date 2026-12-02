from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.research_study import ResearchStudyService


@inject
def get_research_study_service(
    service: ResearchStudyService = Depends(
        Provide[Container.research_study.research_study_service]
    ),
) -> ResearchStudyService:
    return service
