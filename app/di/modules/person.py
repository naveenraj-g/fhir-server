from dependency_injector import containers, providers

from app.repository.person import PersonRepository
from app.services.person import PersonService


class PersonContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    person_repository = providers.Factory(
        PersonRepository,
        session_factory=core.database.provided.session,
    )

    person_service = providers.Factory(
        PersonService,
        repository=person_repository,
    )
