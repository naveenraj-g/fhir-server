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
from app.di.dependencies.composition import get_composition_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.composition.search import composition_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.composition import (
    CompositionCreateSchema,
    CompositionPatchSchema,
)
from app.services.composition import CompositionService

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

# Composition always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_composition",
    summary="Create a new Composition resource",
    description=(
        "Records a composition - the header and sections of a clinical document such as a "
        "discharge summary or a consultation note: its type, subject, authors, attesters, events "
        "and sections with their narrative and referenced data. The request body is a FHIR R4 "
        "Composition resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/composition.html); every supplied element is stored as sent. "
        "`status`, `type`, `date`, `author` and `title` are required. The body is checked against "
        "base FHIR R4: any valid R4 element is accepted (server-managed `id`/`meta` are ignored); "
        "a key that is not FHIR at all is rejected with 422. Every relative `Type/<id>` to a "
        "resource of this server, at any depth of the sections, is rejected with 422 if it does "
        "not exist in the caller's org; an absolute URL or a logical reference is stored as sent. "
        "This stores the Composition only; it does not build a document Bundle. "
        + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_composition(
    payload: CompositionCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("composition", "create")),
    composition_service: CompositionService = Depends(get_composition_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new Composition resource",
        extra={"event": "route.create_composition"},
    )
    log_payload(logger, "composition.create.payload", payload)
    composition = await composition_service.create_composition(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        composition_service._to_fhir(composition),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# Composition search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = composition_search()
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
    composition_service: CompositionService,
):
    search_url, fhir_base = search_urls(request, "search_compositions")
    (
        search_request,
        rows,
        total,
        included,
    ) = await composition_service.search_compositions(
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
    operation_id="search_compositions",
    summary="Search Composition resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_compositions(
    request: Request,
    actor: AuthUser = Depends(require_permission("composition", "read")),
    composition_service: CompositionService = Depends(get_composition_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search Composition resources",
        extra={"event": "route.search_compositions"},
    )
    return await _search(request, get_query(request), actor, composition_service)


@router.post(
    "/_search",
    operation_id="search_compositions_post",
    summary="Search Composition resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_compositions_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("composition", "read")),
    composition_service: CompositionService = Depends(get_composition_service),
):
    logger.info(
        "Search Composition resources (POST _search)",
        extra={"event": "route.search_compositions_post"},
    )
    return await _search(request, await post_query(request), actor, composition_service)


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{composition_id}",
    operation_id="get_composition_by_id",
    summary="Retrieve a Composition resource by public composition_id",
    description=(
        "Scoped to the caller's own org — get_composition_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_composition(
    request: Request,
    composition_id: int = Path(..., ge=1, description="Public composition identifier."),
    actor: AuthUser = Depends(require_permission("composition", "read")),
    composition_service: CompositionService = Depends(get_composition_service),
):
    logger.info(
        "Retrieve a Composition resource by public composition_id",
        extra={
            "event": "route.get_composition_by_id",
            "composition_id": composition_id,
        },
    )
    composition = await composition_service.get_composition_scoped(
        composition_id, actor.org_id
    )
    return fhir_response(composition_service._to_fhir(composition))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{composition_id}",
    operation_id="patch_composition",
    summary="Update a Composition resource",
    description=(
        "The request body is a partial FHIR R4 Composition (merge-patch on top-level elements). "
        "Only supplied elements are written; omitted elements are left unchanged. A supplied list "
        "(author, attester, event, section, relatesTo) atomically replaces the stored entries, a "
        "supplied `type`, `subject` or `encounter` replaces the whole value, and `null` clears an "
        "optional element. Scoped to the caller's own org — patch_composition() raises "
        "NotFoundError (404, not 403 — avoids leaking that a composition with this id exists in "
        "another org) if actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_composition(
    payload: CompositionPatchSchema,
    request: Request,
    composition_id: int = Path(..., ge=1, description="Public composition identifier."),
    actor: AuthUser = Depends(require_permission("composition", "update")),
    composition_service: CompositionService = Depends(get_composition_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_composition()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a Composition resource",
        extra={
            "event": "route.patch_composition",
            "composition_id": composition_id,
        },
    )
    log_payload(logger, "composition.patch.payload", payload)
    updated = await composition_service.patch_composition(
        composition_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(composition_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{composition_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_composition",
    summary="Delete a Composition resource",
    description=(
        "Permanently deletes the Composition and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "composition exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_composition(
    composition_id: int = Path(..., ge=1, description="Public composition identifier."),
    actor: AuthUser = Depends(require_permission("composition", "delete")),
    composition_service: CompositionService = Depends(get_composition_service),
):
    """delete_composition() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a Composition resource",
        extra={
            "event": "route.delete_composition",
            "composition_id": composition_id,
        },
    )
    await composition_service.delete_composition(composition_id, org_id=actor.org_id)
