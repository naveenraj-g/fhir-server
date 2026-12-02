from dependency_injector import containers, providers

from app.repository.organization_affiliation import OrganizationAffiliationRepository
from app.services.organization_affiliation import OrganizationAffiliationService


class OrganizationAffiliationContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    organization_affiliation_repository = providers.Factory(
        OrganizationAffiliationRepository,
        session_factory=core.database.provided.session,
    )

    organization_affiliation_service = providers.Factory(
        OrganizationAffiliationService,
        repository=organization_affiliation_repository,
    )
