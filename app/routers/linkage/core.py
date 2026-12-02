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
from app.di.dependencies.linkage import get_linkage_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.linkage.search import linkage_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.linkage import (
    LinkageCreateSchema,
    LinkagePatchSchema,
)
from app.services.linkage import LinkageService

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

# Linkage always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_linkage",
    summary="Create a new Linkage resource",
    description=(
        "Records a linkage - an assertion that several resources (possibly in different "
        "systems) refer to the same thing: who made it, whether it is active and its "
        "items, each a resource with a type of source, alternate or historical. The "
        "request body is a FHIR R4 Linkage resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/linkage.html); every supplied element is stored as "
        "sent. At least one `item` is required. **The server only stores the linkage: it "
        "does not merge records, follow the links or change the linked resources.** The "
        "body is "
        "checked against base FHIR R4: any valid R4 element is accepted (server-managed "
        "`id`/`meta` are ignored); a key that is not FHIR at all is rejected with 422. "
        "Every relative `Type/<id>` to a resource of this server is rejected with 422 if "
        "it does not exist in the caller org; an absolute URL or a logical reference is "
        "stored as sent. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_linkage(
    payload: LinkageCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("linkage", "create")),
    linkage_service: LinkageService = Depends(get_linkage_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new Linkage resource",
        extra={"event": "route.create_linkage"},
    )
    log_payload(logger, "linkage.create.payload", payload)
    linkage = await linkage_service.create_linkage(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        linkage_service._to_fhir(linkage),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# Linkage search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = linkage_search()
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
    linkage_service: LinkageService,
):
    search_url, fhir_base = search_urls(request, "search_linkages")
    (
        search_request,
        rows,
        total,
        included,
    ) = await linkage_service.search_linkages(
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
    operation_id="search_linkages",
    summary="Search Linkage resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_linkages(
    request: Request,
    actor: AuthUser = Depends(require_permission("linkage", "read")),
    linkage_service: LinkageService = Depends(get_linkage_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search Linkage resources",
        extra={"event": "route.search_linkages"},
    )
    return await _search(request, get_query(request), actor, linkage_service)


@router.post(
    "/_search",
    operation_id="search_linkages_post",
    summary="Search Linkage resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_linkages_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("linkage", "read")),
    linkage_service: LinkageService = Depends(get_linkage_service),
):
    logger.info(
        "Search Linkage resources (POST _search)",
        extra={"event": "route.search_linkages_post"},
    )
    return await _search(request, await post_query(request), actor, linkage_service)


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{linkage_id}",
    operation_id="get_linkage_by_id",
    summary="Retrieve a Linkage resource by public linkage_id",
    description=(
        "Scoped to the caller's own org — get_linkage_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_linkage(
    request: Request,
    linkage_id: int = Path(..., ge=1, description="Public linkage identifier."),
    actor: AuthUser = Depends(require_permission("linkage", "read")),
    linkage_service: LinkageService = Depends(get_linkage_service),
):
    logger.info(
        "Retrieve a Linkage resource by public linkage_id",
        extra={
            "event": "route.get_linkage_by_id",
            "linkage_id": linkage_id,
        },
    )
    linkage = await linkage_service.get_linkage_scoped(linkage_id, actor.org_id)
    return fhir_response(linkage_service._to_fhir(linkage))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{linkage_id}",
    operation_id="patch_linkage",
    summary="Update a Linkage resource",
    description=(
        "The request body is a partial FHIR R4 Linkage (merge-patch on top-level "
        "elements). Only supplied elements are written; omitted elements are left "
        "unchanged. A supplied list (item) atomically "
        "replaces the stored entries, and `null` clears an element. Scoped to the "
        "own org of the caller - patch_linkage() raises NotFoundError (404, not 403 "
        "- avoids leaking that a linkage with this id exists in another org) if "
        "actor.org_id does not match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_linkage(
    payload: LinkagePatchSchema,
    request: Request,
    linkage_id: int = Path(..., ge=1, description="Public linkage identifier."),
    actor: AuthUser = Depends(require_permission("linkage", "update")),
    linkage_service: LinkageService = Depends(get_linkage_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_linkage()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a Linkage resource",
        extra={
            "event": "route.patch_linkage",
            "linkage_id": linkage_id,
        },
    )
    log_payload(logger, "linkage.patch.payload", payload)
    updated = await linkage_service.patch_linkage(
        linkage_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(linkage_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{linkage_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_linkage",
    summary="Delete a Linkage resource",
    description=(
        "Permanently deletes the Linkage and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "linkage exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_linkage(
    linkage_id: int = Path(..., ge=1, description="Public linkage identifier."),
    actor: AuthUser = Depends(require_permission("linkage", "delete")),
    linkage_service: LinkageService = Depends(get_linkage_service),
):
    """delete_linkage() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a Linkage resource",
        extra={
            "event": "route.delete_linkage",
            "linkage_id": linkage_id,
        },
    )
    await linkage_service.delete_linkage(linkage_id, org_id=actor.org_id)
