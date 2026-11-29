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
from app.di.dependencies.provenance import get_provenance_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.provenance.search import provenance_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.provenance import (
    ProvenanceCreateSchema,
    ProvenancePatchSchema,
)
from app.services.provenance import ProvenanceService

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

# Provenance always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_provenance",
    summary="Create a new Provenance resource",
    description=(
        "Records the provenance of one or more resources - who did what to them, when, where, on "
        "whose behalf and from which sources, optionally signed. The request body is a FHIR R4 "
        "Provenance resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/provenance.html); every supplied element is stored as sent. "
        "`target`, `recorded` and `agent` (with `who`) are required. The body is checked against "
        "base FHIR R4: any valid R4 element is accepted (server-managed `id`/`meta` are ignored); "
        "a key that is not FHIR at all is rejected with 422. Every relative `Type/<id>` to a "
        "resource of this server - a target, an agent, an entity source, the location - is "
        "rejected with 422 if it does not exist in the caller's org; an absolute URL or a logical "
        "reference is stored as sent. The server does not create Provenance by itself. "
        + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_provenance(
    payload: ProvenanceCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("provenance", "create")),
    provenance_service: ProvenanceService = Depends(get_provenance_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new Provenance resource",
        extra={"event": "route.create_provenance"},
    )
    log_payload(logger, "provenance.create.payload", payload)
    provenance = await provenance_service.create_provenance(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        provenance_service._to_fhir(provenance),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# Provenance search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = provenance_search()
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
    provenance_service: ProvenanceService,
):
    search_url, fhir_base = search_urls(request, "search_provenances")
    (
        search_request,
        rows,
        total,
        included,
    ) = await provenance_service.search_provenances(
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
    operation_id="search_provenances",
    summary="Search Provenance resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_provenances(
    request: Request,
    actor: AuthUser = Depends(require_permission("provenance", "read")),
    provenance_service: ProvenanceService = Depends(get_provenance_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search Provenance resources",
        extra={"event": "route.search_provenances"},
    )
    return await _search(request, get_query(request), actor, provenance_service)


@router.post(
    "/_search",
    operation_id="search_provenances_post",
    summary="Search Provenance resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_provenances_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("provenance", "read")),
    provenance_service: ProvenanceService = Depends(get_provenance_service),
):
    logger.info(
        "Search Provenance resources (POST _search)",
        extra={"event": "route.search_provenances_post"},
    )
    return await _search(request, await post_query(request), actor, provenance_service)


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{provenance_id}",
    operation_id="get_provenance_by_id",
    summary="Retrieve a Provenance resource by public provenance_id",
    description=(
        "Scoped to the caller's own org — get_provenance_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_provenance(
    request: Request,
    provenance_id: int = Path(..., ge=1, description="Public provenance identifier."),
    actor: AuthUser = Depends(require_permission("provenance", "read")),
    provenance_service: ProvenanceService = Depends(get_provenance_service),
):
    logger.info(
        "Retrieve a Provenance resource by public provenance_id",
        extra={
            "event": "route.get_provenance_by_id",
            "provenance_id": provenance_id,
        },
    )
    provenance = await provenance_service.get_provenance_scoped(
        provenance_id, actor.org_id
    )
    return fhir_response(provenance_service._to_fhir(provenance))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{provenance_id}",
    operation_id="patch_provenance",
    summary="Update a Provenance resource",
    description=(
        "The request body is a partial FHIR R4 Provenance (merge-patch on top-level elements). "
        "Only supplied elements are written; omitted elements are left unchanged. A supplied list "
        "(target, agent, entity, signature) atomically replaces the stored entries, a supplied "
        "`location` replaces the whole value, and `null` clears an optional element. "
        "Scoped to the caller's own org — patch_provenance() raises NotFoundError (404, not "
        "403 — avoids leaking that a provenance with this id exists in another org) if "
        "actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_provenance(
    payload: ProvenancePatchSchema,
    request: Request,
    provenance_id: int = Path(..., ge=1, description="Public provenance identifier."),
    actor: AuthUser = Depends(require_permission("provenance", "update")),
    provenance_service: ProvenanceService = Depends(get_provenance_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_provenance()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a Provenance resource",
        extra={
            "event": "route.patch_provenance",
            "provenance_id": provenance_id,
        },
    )
    log_payload(logger, "provenance.patch.payload", payload)
    updated = await provenance_service.patch_provenance(
        provenance_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(provenance_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{provenance_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_provenance",
    summary="Delete a Provenance resource",
    description=(
        "Permanently deletes the Provenance and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "provenance exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_provenance(
    provenance_id: int = Path(..., ge=1, description="Public provenance identifier."),
    actor: AuthUser = Depends(require_permission("provenance", "delete")),
    provenance_service: ProvenanceService = Depends(get_provenance_service),
):
    """delete_provenance() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a Provenance resource",
        extra={
            "event": "route.delete_provenance",
            "provenance_id": provenance_id,
        },
    )
    await provenance_service.delete_provenance(provenance_id, org_id=actor.org_id)
