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
from app.di.dependencies.list_resource import get_list_resource_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.list_resource.search import list_resource_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.list_resource import (
    ListCreateSchema,
    ListPatchSchema,
)
from app.services.list_resource import ListService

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

# List always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_list",
    summary="Create a new List resource",
    description=(
        "Records a list - a curated collection of resources such as a problem list, a "
        "medication list or a worklist: its status and mode, what it is for, whom it is about "
        "and its entries. The request body is a FHIR R4 List resource (camelCase, nested "
        "datatypes - https://www.hl7.org/fhir/R4/list.html); every supplied element is stored as "
        "sent. `status` and `mode` are required, and every entry needs an `item`. The body is "
        "checked against base FHIR R4: any valid R4 element is accepted (server-managed "
        "`id`/`meta` are ignored); a key that is not FHIR at all is rejected with 422. Every "
        "relative `Type/<id>` to a resource of this server is rejected with 422 if it does not "
        "exist in the caller's org; an absolute URL or a logical reference is stored as sent. "
        + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_list(
    payload: ListCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("list", "create")),
    list_resource_service: ListService = Depends(get_list_resource_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new List resource",
        extra={"event": "route.create_list"},
    )
    log_payload(logger, "list.create.payload", payload)
    list_resource = await list_resource_service.create_list_resource(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        list_resource_service._to_fhir(list_resource),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# List search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = list_resource_search()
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
    list_resource_service: ListService,
):
    search_url, fhir_base = search_urls(request, "search_lists")
    (
        search_request,
        rows,
        total,
        included,
    ) = await list_resource_service.search_list_resources(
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
    operation_id="search_lists",
    summary="Search List resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_lists(
    request: Request,
    actor: AuthUser = Depends(require_permission("list", "read")),
    list_resource_service: ListService = Depends(get_list_resource_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search List resources",
        extra={"event": "route.search_lists"},
    )
    return await _search(request, get_query(request), actor, list_resource_service)


@router.post(
    "/_search",
    operation_id="search_lists_post",
    summary="Search List resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_lists_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("list", "read")),
    list_resource_service: ListService = Depends(get_list_resource_service),
):
    logger.info(
        "Search List resources (POST _search)",
        extra={"event": "route.search_lists_post"},
    )
    return await _search(
        request, await post_query(request), actor, list_resource_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{list_resource_id}",
    operation_id="get_list_by_id",
    summary="Retrieve a List resource by public list_resource_id",
    description=(
        "Scoped to the caller's own org — get_list_resource_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_list_by_id(
    request: Request,
    list_resource_id: int = Path(..., ge=1, description="Public list identifier."),
    actor: AuthUser = Depends(require_permission("list", "read")),
    list_resource_service: ListService = Depends(get_list_resource_service),
):
    logger.info(
        "Retrieve a List resource by public list_resource_id",
        extra={
            "event": "route.get_list_by_id",
            "list_resource_id": list_resource_id,
        },
    )
    list_resource = await list_resource_service.get_list_resource_scoped(
        list_resource_id, actor.org_id
    )
    return fhir_response(list_resource_service._to_fhir(list_resource))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{list_resource_id}",
    operation_id="patch_list",
    summary="Update a List resource",
    description=(
        "The request body is a partial FHIR R4 List (merge-patch on top-level elements). "
        "Only supplied elements are written; omitted elements are left unchanged. A supplied list "
        "(entry, note, identifier) atomically replaces the stored entries - there is no way to "
        "add or remove a single entry - a supplied `code`, `subject`, `encounter` or `source` "
        "replaces the whole value, and `null` clears an optional element. Scoped to the caller's "
        "own org — patch_list_resource() raises NotFoundError (404, not 403 — avoids leaking "
        "that a list with this id exists in another org) if actor.org_id doesn't match. "
        + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_list(
    payload: ListPatchSchema,
    request: Request,
    list_resource_id: int = Path(..., ge=1, description="Public list identifier."),
    actor: AuthUser = Depends(require_permission("list", "update")),
    list_resource_service: ListService = Depends(get_list_resource_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_list_resource()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a List resource",
        extra={
            "event": "route.patch_list",
            "list_resource_id": list_resource_id,
        },
    )
    log_payload(logger, "list.patch.payload", payload)
    updated = await list_resource_service.patch_list_resource(
        list_resource_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(list_resource_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{list_resource_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_list",
    summary="Delete a List resource",
    description=(
        "Permanently deletes the List and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "list exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_list(
    list_resource_id: int = Path(..., ge=1, description="Public list identifier."),
    actor: AuthUser = Depends(require_permission("list", "delete")),
    list_resource_service: ListService = Depends(get_list_resource_service),
):
    """delete_list_resource() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a List resource",
        extra={
            "event": "route.delete_list",
            "list_resource_id": list_resource_id,
        },
    )
    await list_resource_service.delete_list_resource(
        list_resource_id, org_id=actor.org_id
    )
