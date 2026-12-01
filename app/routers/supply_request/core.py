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
from app.di.dependencies.supply_request import get_supply_request_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.supply_request.search import supply_request_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.supply_request import (
    SupplyRequestCreateSchema,
    SupplyRequestPatchSchema,
)
from app.services.supply_request import SupplyRequestService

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

# SupplyRequest always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_supply_request",
    summary="Create a new SupplyRequest resource",
    description=(
        "Records a supply request - a record of a request for a medication, substance or "
        "device used in healthcare: what is wanted, how much, who asked for it, who should "
        "supply it and where it should go. The request body is a FHIR R4 SupplyRequest "
        "resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/supplyrequest.html); every supplied element is stored as "
        "sent. R4 requires `item[x]` and `quantity`: a create without `quantity` is "
        "rejected, while a missing `item[x]` is caught only by the Java validator "
        "backend. The server only stores the request: it "
        "supplies nothing. The body is checked against base FHIR R4: any valid R4 element is "
        "accepted (server-managed `id`/`meta` are ignored); a key that is not FHIR at all is "
        "rejected with 422. Every relative `Type/<id>` to a resource of this server is "
        "rejected with 422 if it does not exist in the caller's org; an absolute URL or a "
        "logical reference is stored as sent. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_supply_request(
    payload: SupplyRequestCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("supply_request", "create")),
    supply_request_service: SupplyRequestService = Depends(get_supply_request_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new SupplyRequest resource",
        extra={"event": "route.create_supply_request"},
    )
    log_payload(logger, "supply_request.create.payload", payload)
    supply_request = await supply_request_service.create_supply_request(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        supply_request_service._to_fhir(supply_request),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# SupplyRequest search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = supply_request_search()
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
    supply_request_service: SupplyRequestService,
):
    search_url, fhir_base = search_urls(request, "search_supply_requests")
    (
        search_request,
        rows,
        total,
        included,
    ) = await supply_request_service.search_supply_requests(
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
    operation_id="search_supply_requests",
    summary="Search SupplyRequest resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_supply_requests(
    request: Request,
    actor: AuthUser = Depends(require_permission("supply_request", "read")),
    supply_request_service: SupplyRequestService = Depends(get_supply_request_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search SupplyRequest resources",
        extra={"event": "route.search_supply_requests"},
    )
    return await _search(request, get_query(request), actor, supply_request_service)


@router.post(
    "/_search",
    operation_id="search_supply_requests_post",
    summary="Search SupplyRequest resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_supply_requests_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("supply_request", "read")),
    supply_request_service: SupplyRequestService = Depends(get_supply_request_service),
):
    logger.info(
        "Search SupplyRequest resources (POST _search)",
        extra={"event": "route.search_supply_requests_post"},
    )
    return await _search(
        request, await post_query(request), actor, supply_request_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{supply_request_id}",
    operation_id="get_supply_request_by_id",
    summary="Retrieve a SupplyRequest resource by public supply_request_id",
    description=(
        "Scoped to the caller's own org — get_supply_request_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_supply_request(
    request: Request,
    supply_request_id: int = Path(
        ..., ge=1, description="Public supply_request identifier."
    ),
    actor: AuthUser = Depends(require_permission("supply_request", "read")),
    supply_request_service: SupplyRequestService = Depends(get_supply_request_service),
):
    logger.info(
        "Retrieve a SupplyRequest resource by public supply_request_id",
        extra={
            "event": "route.get_supply_request_by_id",
            "supply_request_id": supply_request_id,
        },
    )
    supply_request = await supply_request_service.get_supply_request_scoped(
        supply_request_id, actor.org_id
    )
    return fhir_response(supply_request_service._to_fhir(supply_request))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{supply_request_id}",
    operation_id="patch_supply_request",
    summary="Update a SupplyRequest resource",
    description=(
        "The request body is a partial FHIR R4 SupplyRequest (merge-patch on top-level "
        "elements). Only supplied elements are written; omitted elements are left unchanged. "
        "A supplied list (identifier, parameter, supplier, reasonCode, ...) atomically "
        "replaces the stored entries, a supplied reference replaces the whole value, and "
        "`null` clears an element. Scoped to the caller's own org — patch_supply_request() "
        "raises NotFoundError (404, not 403 — avoids leaking that a supply request with this "
        "id exists in another org) if actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_supply_request(
    payload: SupplyRequestPatchSchema,
    request: Request,
    supply_request_id: int = Path(
        ..., ge=1, description="Public supply_request identifier."
    ),
    actor: AuthUser = Depends(require_permission("supply_request", "update")),
    supply_request_service: SupplyRequestService = Depends(get_supply_request_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_supply_request()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a SupplyRequest resource",
        extra={
            "event": "route.patch_supply_request",
            "supply_request_id": supply_request_id,
        },
    )
    log_payload(logger, "supply_request.patch.payload", payload)
    updated = await supply_request_service.patch_supply_request(
        supply_request_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(supply_request_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{supply_request_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_supply_request",
    summary="Delete a SupplyRequest resource",
    description=(
        "Permanently deletes the SupplyRequest and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "supply_request exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_supply_request(
    supply_request_id: int = Path(
        ..., ge=1, description="Public supply_request identifier."
    ),
    actor: AuthUser = Depends(require_permission("supply_request", "delete")),
    supply_request_service: SupplyRequestService = Depends(get_supply_request_service),
):
    """delete_supply_request() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a SupplyRequest resource",
        extra={
            "event": "route.delete_supply_request",
            "supply_request_id": supply_request_id,
        },
    )
    await supply_request_service.delete_supply_request(
        supply_request_id, org_id=actor.org_id
    )
