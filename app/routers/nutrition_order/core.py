from fastapi import APIRouter, Depends, Path, Request, status

from app.auth.models import AuthUser
from app.auth.rbac import require_permission
from app.core.config import settings
from app.core.content_negotiation import (
    FHIRJSONResponse,
    fhir_response,
    require_fhir_json,
)
from app.core.logging import get_logger, log_payload
from app.di.dependencies.nutrition_order import get_nutrition_order_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.nutrition_order.search import nutrition_order_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.nutrition_order import (
    NutritionOrderCreateSchema,
    NutritionOrderPatchSchema,
)
from app.services.nutrition_order import NutritionOrderService

from ._responses import (
    _CONTENT_NEG,
    _ERR_NOT_ACCEPTABLE,
    _ERR_NOT_FOUND,
    _ERR_SEARCH,
    _ERR_VALIDATION,
    _LIST_200,
    _SINGLE_200,
    _SINGLE_201,
)

# NutritionOrder always responds with FHIR R4 JSON, whatever the Accept
# header says — only a client that rules JSON out
# entirely (Accept: application/fhir+xml, _format=xml) gets a 406.
router = APIRouter(
    default_response_class=FHIRJSONResponse,
    dependencies=[Depends(require_fhir_json)],
    responses={**_ERR_NOT_ACCEPTABLE},
)

logger = get_logger(__name__)

# ── Create ─────────────────────────────────────────────────────────────────────


@router.post(
    "/",
    status_code=status.HTTP_201_CREATED,
    operation_id="create_nutrition_order",
    summary="Create a new NutritionOrder resource",
    description=(
        "Records a nutrition order - a request for a patient's diet, nutritional supplement "
        "or enteral / infant formula: what to give, in what texture and quantity, on what "
        "schedule, and who ordered it. The request body is a FHIR R4 NutritionOrder resource "
        "(camelCase, nested datatypes - https://www.hl7.org/fhir/R4/nutritionorder.html); "
        "every supplied element is stored as sent. `status`, `intent`, `patient` and "
        "`dateTime` are required. The server only stores the order: it supplies nothing. The "
        "body is checked against base FHIR R4: any valid R4 element is accepted "
        "(server-managed `id`/`meta` are ignored); a key that is not FHIR at all is rejected "
        "with 422. Every relative `Type/<id>` to a resource of this server is rejected with "
        "422 if it does not exist in the caller's org; an absolute URL, a canonical or a "
        "logical reference is stored as sent. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_nutrition_order(
    payload: NutritionOrderCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("nutrition_order", "create")),
    nutrition_order_service: NutritionOrderService = Depends(
        get_nutrition_order_service
    ),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new NutritionOrder resource",
        extra={"event": "route.create_nutrition_order"},
    )
    log_payload(logger, "nutrition_order.create.payload", payload)
    nutrition_order = await nutrition_order_service.create_nutrition_order(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        nutrition_order_service._to_fhir(nutrition_order),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# NutritionOrder search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = nutrition_order_search()
_SEARCH_PARAMETERS = search_parameters(
    _SEARCH_REGISTRY, settings.pagination.max_limit, settings.pagination.default_limit
)
_SEARCH_DESCRIPTION = (
    search_description(_SEARCH_REGISTRY)
    + " Always scoped to the caller's own org (from the verified token) — `org_id` is not a "
    "client-suppliable filter. " + _CONTENT_NEG
)
_FORM_BODY = {
    "required": False,
    "content": {
        "application/x-www-form-urlencoded": {
            "schema": {
                "type": "object",
                "properties": {
                    p["name"]: {**p["schema"], "description": p["description"]}
                    for p in _SEARCH_PARAMETERS
                    if p["in"] == "query"
                },
            }
        }
    },
}


async def _search(
    request: Request,
    query: list[tuple[str, str]],
    actor: AuthUser,
    nutrition_order_service: NutritionOrderService,
):
    search_url, fhir_base = search_urls(request, "search_nutrition_orders")
    (
        search_request,
        rows,
        total,
        included,
    ) = await nutrition_order_service.search_nutrition_orders(
        query,
        actor.org_id,
        strict=strict_handling(request),
        fhir_base=fhir_base,
    )
    return searchset_response(
        registry=_SEARCH_REGISTRY,
        search_request=search_request,
        search_url=search_url,
        fhir_base=fhir_base,
        rows=rows,
        total=total,
        included=included,
    )


@router.get(
    "/",
    operation_id="search_nutrition_orders",
    summary="Search NutritionOrder resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_nutrition_orders(
    request: Request,
    actor: AuthUser = Depends(require_permission("nutrition_order", "read")),
    nutrition_order_service: NutritionOrderService = Depends(
        get_nutrition_order_service
    ),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search NutritionOrder resources",
        extra={"event": "route.search_nutrition_orders"},
    )
    return await _search(request, get_query(request), actor, nutrition_order_service)


@router.post(
    "/_search",
    operation_id="search_nutrition_orders_post",
    summary="Search NutritionOrder resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_nutrition_orders_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("nutrition_order", "read")),
    nutrition_order_service: NutritionOrderService = Depends(
        get_nutrition_order_service
    ),
):
    logger.info(
        "Search NutritionOrder resources (POST _search)",
        extra={"event": "route.search_nutrition_orders_post"},
    )
    return await _search(
        request, await post_query(request), actor, nutrition_order_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{nutrition_order_id}",
    operation_id="get_nutrition_order_by_id",
    summary="Retrieve a NutritionOrder resource by public nutrition_order_id",
    description=(
        "Scoped to the caller's own org — get_nutrition_order_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_nutrition_order(
    request: Request,
    nutrition_order_id: int = Path(
        ..., ge=1, description="Public nutrition_order identifier."
    ),
    actor: AuthUser = Depends(require_permission("nutrition_order", "read")),
    nutrition_order_service: NutritionOrderService = Depends(
        get_nutrition_order_service
    ),
):
    logger.info(
        "Retrieve a NutritionOrder resource by public nutrition_order_id",
        extra={
            "event": "route.get_nutrition_order_by_id",
            "nutrition_order_id": nutrition_order_id,
        },
    )
    nutrition_order = await nutrition_order_service.get_nutrition_order_scoped(
        nutrition_order_id, actor.org_id
    )
    return fhir_response(nutrition_order_service._to_fhir(nutrition_order))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{nutrition_order_id}",
    operation_id="patch_nutrition_order",
    summary="Update a NutritionOrder resource",
    description=(
        "The request body is a partial FHIR R4 NutritionOrder (merge-patch on top-level "
        "elements). Only supplied elements are written; omitted elements are left unchanged. "
        "A supplied list (identifier, allergyIntolerance, supplement, note, ...) atomically "
        "replaces the stored entries, a supplied reference or backbone element (oralDiet, "
        "enteralFormula) replaces the whole value, and `null` clears an element. Scoped to "
        "the caller's own org — patch_nutrition_order() raises NotFoundError (404, not 403 "
        "— avoids leaking that an order with this id exists in another org) if actor.org_id "
        "doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_nutrition_order(
    payload: NutritionOrderPatchSchema,
    request: Request,
    nutrition_order_id: int = Path(
        ..., ge=1, description="Public nutrition_order identifier."
    ),
    actor: AuthUser = Depends(require_permission("nutrition_order", "update")),
    nutrition_order_service: NutritionOrderService = Depends(
        get_nutrition_order_service
    ),
):
    """updated_by comes from the verified JWT (actor.sub); patch_nutrition_order()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a NutritionOrder resource",
        extra={
            "event": "route.patch_nutrition_order",
            "nutrition_order_id": nutrition_order_id,
        },
    )
    log_payload(logger, "nutrition_order.patch.payload", payload)
    updated = await nutrition_order_service.patch_nutrition_order(
        nutrition_order_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(nutrition_order_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{nutrition_order_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_nutrition_order",
    summary="Delete a NutritionOrder resource",
    description=(
        "Permanently deletes the NutritionOrder and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "nutrition_order exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_nutrition_order(
    nutrition_order_id: int = Path(
        ..., ge=1, description="Public nutrition_order identifier."
    ),
    actor: AuthUser = Depends(require_permission("nutrition_order", "delete")),
    nutrition_order_service: NutritionOrderService = Depends(
        get_nutrition_order_service
    ),
):
    """delete_nutrition_order() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a NutritionOrder resource",
        extra={
            "event": "route.delete_nutrition_order",
            "nutrition_order_id": nutrition_order_id,
        },
    )
    await nutrition_order_service.delete_nutrition_order(
        nutrition_order_id, org_id=actor.org_id
    )
