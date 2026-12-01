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
from app.di.dependencies.request_group import get_request_group_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.request_group.search import request_group_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.request_group import (
    RequestGroupCreateSchema,
    RequestGroupPatchSchema,
)
from app.services.request_group import RequestGroupService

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

# RequestGroup always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_request_group",
    summary="Create a new RequestGroup resource",
    description=(
        "Records a request group - a set of related requests that can be applied to one "
        "patient or group, such as the actions of an order set or a decision-support "
        "recommendation, and how they relate to each other. The request body is a FHIR R4 "
        "RequestGroup resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/requestgroup.html); every supplied element is stored as "
        "sent. `status` and `intent` are required. The server only stores the group: it "
        "creates and carries out none of its requests. The body is checked against base FHIR "
        "R4: any valid R4 element is accepted (server-managed `id`/`meta` are ignored); a key "
        "that is not FHIR at all is rejected with 422. Every relative `Type/<id>` to a "
        "resource of this server is rejected with 422 if it does not exist in the caller's "
        "org; an absolute URL, a canonical or a logical reference is stored as sent. "
        + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_request_group(
    payload: RequestGroupCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("request_group", "create")),
    request_group_service: RequestGroupService = Depends(get_request_group_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new RequestGroup resource",
        extra={"event": "route.create_request_group"},
    )
    log_payload(logger, "request_group.create.payload", payload)
    request_group = await request_group_service.create_request_group(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        request_group_service._to_fhir(request_group),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# RequestGroup search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = request_group_search()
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
    request_group_service: RequestGroupService,
):
    search_url, fhir_base = search_urls(request, "search_request_groups")
    (
        search_request,
        rows,
        total,
        included,
    ) = await request_group_service.search_request_groups(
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
    operation_id="search_request_groups",
    summary="Search RequestGroup resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_request_groups(
    request: Request,
    actor: AuthUser = Depends(require_permission("request_group", "read")),
    request_group_service: RequestGroupService = Depends(get_request_group_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search RequestGroup resources",
        extra={"event": "route.search_request_groups"},
    )
    return await _search(request, get_query(request), actor, request_group_service)


@router.post(
    "/_search",
    operation_id="search_request_groups_post",
    summary="Search RequestGroup resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_request_groups_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("request_group", "read")),
    request_group_service: RequestGroupService = Depends(get_request_group_service),
):
    logger.info(
        "Search RequestGroup resources (POST _search)",
        extra={"event": "route.search_request_groups_post"},
    )
    return await _search(
        request, await post_query(request), actor, request_group_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{request_group_id}",
    operation_id="get_request_group_by_id",
    summary="Retrieve a RequestGroup resource by public request_group_id",
    description=(
        "Scoped to the caller's own org — get_request_group_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_request_group(
    request: Request,
    request_group_id: int = Path(
        ..., ge=1, description="Public request_group identifier."
    ),
    actor: AuthUser = Depends(require_permission("request_group", "read")),
    request_group_service: RequestGroupService = Depends(get_request_group_service),
):
    logger.info(
        "Retrieve a RequestGroup resource by public request_group_id",
        extra={
            "event": "route.get_request_group_by_id",
            "request_group_id": request_group_id,
        },
    )
    request_group = await request_group_service.get_request_group_scoped(
        request_group_id, actor.org_id
    )
    return fhir_response(request_group_service._to_fhir(request_group))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{request_group_id}",
    operation_id="patch_request_group",
    summary="Update a RequestGroup resource",
    description=(
        "The request body is a partial FHIR R4 RequestGroup (merge-patch on top-level "
        "elements). Only supplied elements are written; omitted elements are left unchanged. "
        "A supplied list (identifier, basedOn, action, note, ...) atomically replaces the "
        "stored entries, a supplied reference replaces the whole value, and `null` clears an "
        "element. Scoped to the caller's own org — patch_request_group() raises NotFoundError "
        "(404, not 403 — avoids leaking that a request group with this id exists in another "
        "org) if actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_request_group(
    payload: RequestGroupPatchSchema,
    request: Request,
    request_group_id: int = Path(
        ..., ge=1, description="Public request_group identifier."
    ),
    actor: AuthUser = Depends(require_permission("request_group", "update")),
    request_group_service: RequestGroupService = Depends(get_request_group_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_request_group()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a RequestGroup resource",
        extra={
            "event": "route.patch_request_group",
            "request_group_id": request_group_id,
        },
    )
    log_payload(logger, "request_group.patch.payload", payload)
    updated = await request_group_service.patch_request_group(
        request_group_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(request_group_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{request_group_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_request_group",
    summary="Delete a RequestGroup resource",
    description=(
        "Permanently deletes the RequestGroup and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "request_group exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_request_group(
    request_group_id: int = Path(
        ..., ge=1, description="Public request_group identifier."
    ),
    actor: AuthUser = Depends(require_permission("request_group", "delete")),
    request_group_service: RequestGroupService = Depends(get_request_group_service),
):
    """delete_request_group() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a RequestGroup resource",
        extra={
            "event": "route.delete_request_group",
            "request_group_id": request_group_id,
        },
    )
    await request_group_service.delete_request_group(
        request_group_id, org_id=actor.org_id
    )
