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
from app.di.dependencies.charge_item import get_charge_item_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.charge_item.search import charge_item_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.charge_item import (
    ChargeItemCreateSchema,
    ChargeItemPatchSchema,
)
from app.services.charge_item import ChargeItemService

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

# ChargeItem always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_charge_item",
    summary="Create a new ChargeItem resource",
    description=(
        "Records a charge item - one billable line: what was done or supplied (`code`), for "
        "whom, in which encounter, by whom, in what quantity, any price or factor override and "
        "the accounts it is placed on. The request body is a FHIR R4 ChargeItem resource "
        "(camelCase, nested datatypes - https://www.hl7.org/fhir/R4/chargeitem.html); every "
        "supplied element is stored as sent. `status`, `code` and `subject` are required; "
        "every performer needs an `actor`. The body is checked against base FHIR R4: any valid "
        "R4 element is accepted (server-managed `id`/`meta` are ignored); a key that is not "
        "FHIR at all is rejected with 422. Every relative `Type/<id>` to a resource of this "
        "server is rejected with 422 if it does not exist in the caller's org; an absolute URL "
        "or a logical reference is stored as sent. This stores the charge only; the server "
        "prices nothing and posts nothing to the account. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_charge_item(
    payload: ChargeItemCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("charge_item", "create")),
    charge_item_service: ChargeItemService = Depends(get_charge_item_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new ChargeItem resource",
        extra={"event": "route.create_charge_item"},
    )
    log_payload(logger, "charge_item.create.payload", payload)
    charge_item = await charge_item_service.create_charge_item(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        charge_item_service._to_fhir(charge_item),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# ChargeItem search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = charge_item_search()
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
    charge_item_service: ChargeItemService,
):
    search_url, fhir_base = search_urls(request, "search_charge_items")
    (
        search_request,
        rows,
        total,
        included,
    ) = await charge_item_service.search_charge_items(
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
    operation_id="search_charge_items",
    summary="Search ChargeItem resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_charge_items(
    request: Request,
    actor: AuthUser = Depends(require_permission("charge_item", "read")),
    charge_item_service: ChargeItemService = Depends(get_charge_item_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search ChargeItem resources",
        extra={"event": "route.search_charge_items"},
    )
    return await _search(request, get_query(request), actor, charge_item_service)


@router.post(
    "/_search",
    operation_id="search_charge_items_post",
    summary="Search ChargeItem resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_charge_items_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("charge_item", "read")),
    charge_item_service: ChargeItemService = Depends(get_charge_item_service),
):
    logger.info(
        "Search ChargeItem resources (POST _search)",
        extra={"event": "route.search_charge_items_post"},
    )
    return await _search(request, await post_query(request), actor, charge_item_service)


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{charge_item_id}",
    operation_id="get_charge_item_by_id",
    summary="Retrieve a ChargeItem resource by public charge_item_id",
    description=(
        "Scoped to the caller's own org — get_charge_item_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_charge_item(
    request: Request,
    charge_item_id: int = Path(..., ge=1, description="Public charge item identifier."),
    actor: AuthUser = Depends(require_permission("charge_item", "read")),
    charge_item_service: ChargeItemService = Depends(get_charge_item_service),
):
    logger.info(
        "Retrieve a ChargeItem resource by public charge_item_id",
        extra={
            "event": "route.get_charge_item_by_id",
            "charge_item_id": charge_item_id,
        },
    )
    charge_item = await charge_item_service.get_charge_item_scoped(
        charge_item_id, actor.org_id
    )
    return fhir_response(charge_item_service._to_fhir(charge_item))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{charge_item_id}",
    operation_id="patch_charge_item",
    summary="Update a ChargeItem resource",
    description=(
        "The request body is a partial FHIR R4 ChargeItem (merge-patch on top-level "
        "elements). Only supplied elements are written; omitted elements are left unchanged. A "
        "supplied list (identifier, partOf, performer, reason, service, account, note) "
        "atomically replaces the stored entries, a supplied `code`, `subject`, `context` or "
        "`priceOverride` replaces the whole value, and `null` clears an optional element (null "
        "the other `occurrence[x]` choice when changing it). Scoped to the caller's own org — "
        "patch_charge_item() raises NotFoundError (404, not 403 — avoids leaking that a charge "
        "item with this id exists in another org) if actor.org_id doesn't match. "
        + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_charge_item(
    payload: ChargeItemPatchSchema,
    request: Request,
    charge_item_id: int = Path(..., ge=1, description="Public charge item identifier."),
    actor: AuthUser = Depends(require_permission("charge_item", "update")),
    charge_item_service: ChargeItemService = Depends(get_charge_item_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_charge_item()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a ChargeItem resource",
        extra={
            "event": "route.patch_charge_item",
            "charge_item_id": charge_item_id,
        },
    )
    log_payload(logger, "charge_item.patch.payload", payload)
    updated = await charge_item_service.patch_charge_item(
        charge_item_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(charge_item_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{charge_item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_charge_item",
    summary="Delete a ChargeItem resource",
    description=(
        "Permanently deletes the ChargeItem and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "charge_item exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_charge_item(
    charge_item_id: int = Path(..., ge=1, description="Public charge item identifier."),
    actor: AuthUser = Depends(require_permission("charge_item", "delete")),
    charge_item_service: ChargeItemService = Depends(get_charge_item_service),
):
    """delete_charge_item() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a ChargeItem resource",
        extra={
            "event": "route.delete_charge_item",
            "charge_item_id": charge_item_id,
        },
    )
    await charge_item_service.delete_charge_item(charge_item_id, org_id=actor.org_id)
