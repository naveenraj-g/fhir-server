from dependency_injector.wiring import Provide, inject
from fastapi import Depends

from app.di.container import Container
from app.services.document_manifest import DocumentManifestService


@inject
def get_document_manifest_service(
    service: DocumentManifestService = Depends(
        Provide[Container.document_manifest.document_manifest_service]
    ),
) -> DocumentManifestService:
    return service
