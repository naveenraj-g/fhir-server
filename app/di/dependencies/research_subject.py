from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.research_subject import ResearchSubjectService


@inject
def get_research_subject_service(
    service: ResearchSubjectService = Depends(
        Provide[Container.research_subject.research_subject_service]
    ),
) -> ResearchSubjectService:
    return service
