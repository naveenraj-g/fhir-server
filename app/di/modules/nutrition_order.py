from dependency_injector import containers, providers

from app.repository.nutrition_order import NutritionOrderRepository
from app.services.nutrition_order import NutritionOrderService


class NutritionOrderContainer(containers.DeclarativeContainer):
    core = providers.DependenciesContainer()

    nutrition_order_repository = providers.Factory(
        NutritionOrderRepository,
        session_factory=core.database.provided.session,
    )

    nutrition_order_service = providers.Factory(
        NutritionOrderService,
        repository=nutrition_order_repository,
    )
