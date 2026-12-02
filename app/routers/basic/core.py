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
from app.di.dependencies.basic import get_basic_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.basic.search import basic_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.basic import (
    BasicCreateSchema,
    BasicPatchSchema,
)
from app.services.basic import BasicService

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

# Basic always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_basic",
    summary="Create a new Basic resource",
    description=(
        "Records a Basic resource - a generic record for a concept that has no resource "
        "of its own in FHIR R4 (a referral, an adverse-event-style note, a study "
        "enrollment...): its `code` says what kind of record it is, with an optional "
        "subject, creation date and author. The request body is a FHIR R4 Basic "
        "resource (camelCase, nested datatypes - https://www.hl7.org/fhir/R4/basic.html); "
        "every supplied element is stored as sent. `code` is required. **The server only "
        "stores the record: it attaches no behaviour to any code.** The body is "
        "checked against base FHIR R4: any valid R4 element is accepted (server-managed "
        "`id`/`meta` are ignored); a key that is not FHIR at all is rejected with 422. "
        "Every relative `Type/<id>` to a resource of this server is rejected with 422 if "
        "it does not exist in the caller org; an absolute URL or a logical reference is "
        "stored as sent. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_basic(
    payload: BasicCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("basic", "create")),
    basic_service: BasicService = Depends(get_basic_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new Basic resource",
        extra={"event": "route.create_basic"},
    )
    log_payload(logger, "basic.create.payload", payload)
    basic = await basic_service.create_basic(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        basic_service._to_fhir(basic),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# Basic search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = basic_search()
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
    basic_service: BasicService,
):
    search_url, fhir_base = search_urls(request, "search_basics")
    (
        search_request,
        rows,
        total,
        included,
    ) = await basic_service.search_basics(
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
    operation_id="search_basics",
    summary="Search Basic resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_basics(
    request: Request,
    actor: AuthUser = Depends(require_permission("basic", "read")),
    basic_service: BasicService = Depends(get_basic_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search Basic resources",
        extra={"event": "route.search_basics"},
    )
    return await _search(request, get_query(request), actor, basic_service)


@router.post(
    "/_search",
    operation_id="search_basics_post",
    summary="Search Basic resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_basics_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("basic", "read")),
    basic_service: BasicService = Depends(get_basic_service),
):
    logger.info(
        "Search Basic resources (POST _search)",
        extra={"event": "route.search_basics_post"},
    )
    return await _search(request, await post_query(request), actor, basic_service)


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{basic_id}",
    operation_id="get_basic_by_id",
    summary="Retrieve a Basic resource by public basic_id",
    description=(
        "Scoped to the caller's own org — get_basic_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_basic(
    request: Request,
    basic_id: int = Path(..., ge=1, description="Public basic identifier."),
    actor: AuthUser = Depends(require_permission("basic", "read")),
    basic_service: BasicService = Depends(get_basic_service),
):
    logger.info(
        "Retrieve a Basic resource by public basic_id",
        extra={
            "event": "route.get_basic_by_id",
            "basic_id": basic_id,
        },
    )
    basic = await basic_service.get_basic_scoped(basic_id, actor.org_id)
    return fhir_response(basic_service._to_fhir(basic))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{basic_id}",
    operation_id="patch_basic",
    summary="Update a Basic resource",
    description=(
        "The request body is a partial FHIR R4 Basic (merge-patch on top-level "
        "elements). Only supplied elements are written; omitted elements are left "
        "unchanged. A supplied list (identifier) atomically "
        "replaces the stored entries, and `null` clears an element. Scoped to the "
        "own org of the caller - patch_basic() raises NotFoundError (404, not 403 "
        "- avoids leaking that a basic with this id exists in another org) if "
        "actor.org_id does not match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_basic(
    payload: BasicPatchSchema,
    request: Request,
    basic_id: int = Path(..., ge=1, description="Public basic identifier."),
    actor: AuthUser = Depends(require_permission("basic", "update")),
    basic_service: BasicService = Depends(get_basic_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_basic()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a Basic resource",
        extra={
            "event": "route.patch_basic",
            "basic_id": basic_id,
        },
    )
    log_payload(logger, "basic.patch.payload", payload)
    updated = await basic_service.patch_basic(
        basic_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(basic_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{basic_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_basic",
    summary="Delete a Basic resource",
    description=(
        "Permanently deletes the Basic and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "basic exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_basic(
    basic_id: int = Path(..., ge=1, description="Public basic identifier."),
    actor: AuthUser = Depends(require_permission("basic", "delete")),
    basic_service: BasicService = Depends(get_basic_service),
):
    """delete_basic() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a Basic resource",
        extra={
            "event": "route.delete_basic",
            "basic_id": basic_id,
        },
    )
    await basic_service.delete_basic(basic_id, org_id=actor.org_id)
