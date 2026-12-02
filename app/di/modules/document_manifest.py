from dependency_injector import containers, providers

from app.repository.document_manifest import DocumentManifestRepository
from app.services.document_manifest import DocumentManifestService


class DocumentManifestContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    document_manifest_repository = providers.Factory(
        DocumentManifestRepository,
        session_factory=core.database.provided.session,
    )

    document_manifest_service = providers.Factory(
        DocumentManifestService,
        repository=document_manifest_repository,
    )
