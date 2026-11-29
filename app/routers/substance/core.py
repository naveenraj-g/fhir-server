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
from app.di.dependencies.substance import get_substance_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.substance.search import substance_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.substance import (
    SubstanceCreateSchema,
    SubstancePatchSchema,
)
from app.services.substance import SubstanceService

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

# Substance always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_substance",
    summary="Create a new Substance resource",
    description=(
        "Records a substance - a drug ingredient, an allergen, a chemical, a material or a "
        "packaged quantity of one - with its category, code, ingredients and package instances. The "
        "request body is a FHIR R4 Substance resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/substance.html); every supplied element is stored as sent. "
        "`code` is required. The body is checked against base FHIR R4: any valid R4 element is "
        "accepted (server-managed `id`/`meta` are ignored); a key that is not FHIR at all is "
        "rejected with 422. A relative `Substance/<id>` ingredient and every identifier's "
        "`assigner` are rejected with 422 if they do not exist in the caller's org; an absolute "
        "URL or a logical reference is stored as sent. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_substance(
    payload: SubstanceCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("substance", "create")),
    substance_service: SubstanceService = Depends(get_substance_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new Substance resource",
        extra={"event": "route.create_substance"},
    )
    log_payload(logger, "substance.create.payload", payload)
    substance = await substance_service.create_substance(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        substance_service._to_fhir(substance),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# Substance search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = substance_search()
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
    substance_service: SubstanceService,
):
    search_url, fhir_base = search_urls(request, "search_substances")
    (
        search_request,
        rows,
        total,
        included,
    ) = await substance_service.search_substances(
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
    operation_id="search_substances",
    summary="Search Substance resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_substances(
    request: Request,
    actor: AuthUser = Depends(require_permission("substance", "read")),
    substance_service: SubstanceService = Depends(get_substance_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search Substance resources",
        extra={"event": "route.search_substances"},
    )
    return await _search(request, get_query(request), actor, substance_service)


@router.post(
    "/_search",
    operation_id="search_substances_post",
    summary="Search Substance resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_substances_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("substance", "read")),
    substance_service: SubstanceService = Depends(get_substance_service),
):
    logger.info(
        "Search Substance resources (POST _search)",
        extra={"event": "route.search_substances_post"},
    )
    return await _search(request, await post_query(request), actor, substance_service)


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{substance_id}",
    operation_id="get_substance_by_id",
    summary="Retrieve a Substance resource by public substance_id",
    description=(
        "Scoped to the caller's own org — get_substance_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_substance(
    request: Request,
    substance_id: int = Path(..., ge=1, description="Public substance identifier."),
    actor: AuthUser = Depends(require_permission("substance", "read")),
    substance_service: SubstanceService = Depends(get_substance_service),
):
    logger.info(
        "Retrieve a Substance resource by public substance_id",
        extra={
            "event": "route.get_substance_by_id",
            "substance_id": substance_id,
        },
    )
    substance = await substance_service.get_substance_scoped(substance_id, actor.org_id)
    return fhir_response(substance_service._to_fhir(substance))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{substance_id}",
    operation_id="patch_substance",
    summary="Update a Substance resource",
    description=(
        "The request body is a partial FHIR R4 Substance (merge-patch on top-level elements). "
        "Only supplied elements are written; omitted elements are left unchanged. A supplied list "
        "(identifier, category, instance, ingredient — even `[]`) atomically replaces the stored "
        "entries, a supplied `code` replaces the whole value, and `null` clears an element. "
        "Scoped to the caller's own org — patch_substance() raises NotFoundError (404, not "
        "403 — avoids leaking that a substance with this id exists in another org) if "
        "actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_substance(
    payload: SubstancePatchSchema,
    request: Request,
    substance_id: int = Path(..., ge=1, description="Public substance identifier."),
    actor: AuthUser = Depends(require_permission("substance", "update")),
    substance_service: SubstanceService = Depends(get_substance_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_substance()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a Substance resource",
        extra={
            "event": "route.patch_substance",
            "substance_id": substance_id,
        },
    )
    log_payload(logger, "substance.patch.payload", payload)
    updated = await substance_service.patch_substance(
        substance_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(substance_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{substance_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_substance",
    summary="Delete a Substance resource",
    description=(
        "Permanently deletes the Substance and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "substance exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_substance(
    substance_id: int = Path(..., ge=1, description="Public substance identifier."),
    actor: AuthUser = Depends(require_permission("substance", "delete")),
    substance_service: SubstanceService = Depends(get_substance_service),
):
    """delete_substance() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a Substance resource",
        extra={
            "event": "route.delete_substance",
            "substance_id": substance_id,
        },
    )
    await substance_service.delete_substance(substance_id, org_id=actor.org_id)
