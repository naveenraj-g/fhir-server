from fastapi import APIRouter

from . import core

router = APIRouter(prefix="/nutrition-orders", tags=["NutritionOrders"])
router.include_router(core.router)
