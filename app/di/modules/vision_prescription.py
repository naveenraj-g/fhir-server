from dependency_injector import containers, providers

from app.repository.vision_prescription import VisionPrescriptionRepository
from app.services.vision_prescription import VisionPrescriptionService


class VisionPrescriptionContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    vision_prescription_repository = providers.Factory(
        VisionPrescriptionRepository,
        session_factory=core.database.provided.session,
    )

    vision_prescription_service = providers.Factory(
        VisionPrescriptionService,
        repository=vision_prescription_repository,
    )
