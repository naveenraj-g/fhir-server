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
from app.di.dependencies.claim import get_claim_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.claim.search import claim_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.claim import (
    ClaimCreateSchema,
    ClaimPatchSchema,
)
from app.services.claim import ClaimService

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

# Claim always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_claim",
    summary="Create a new Claim resource",
    description=(
        "Records a claim - a request to an insurer for payment, prior authorization or a "
        "predetermination of healthcare products and services: its type and use, the patient and "
        "provider, the care team, diagnoses, procedures, insurance and billed items. The request "
        "body is a FHIR R4 Claim resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/claim.html); every supplied element is stored as sent. "
        "`status`, `type`, `use`, `patient`, `created`, `provider`, `priority` and `insurance` "
        "are required; every item needs a `sequence` and a `productOrService`. The body is "
        "checked against base FHIR R4: any valid R4 element is accepted (server-managed "
        "`id`/`meta` are ignored); a key that is not FHIR at all is rejected with 422. Every "
        "relative `Type/<id>` to a resource of this server, at any depth of the items, is "
        "rejected with 422 if it does not exist in the caller's org; an absolute URL or a "
        "logical reference is stored as sent. This stores the claim only; the server does not "
        "submit it to an insurer, adjudicate it or check its totals. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_claim(
    payload: ClaimCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("claim", "create")),
    claim_service: ClaimService = Depends(get_claim_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new Claim resource",
        extra={"event": "route.create_claim"},
    )
    log_payload(logger, "claim.create.payload", payload)
    claim = await claim_service.create_claim(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        claim_service._to_fhir(claim),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# Claim search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = claim_search()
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
    claim_service: ClaimService,
):
    search_url, fhir_base = search_urls(request, "search_claims")
    (
        search_request,
        rows,
        total,
        included,
    ) = await claim_service.search_claims(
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
    operation_id="search_claims",
    summary="Search Claim resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_claims(
    request: Request,
    actor: AuthUser = Depends(require_permission("claim", "read")),
    claim_service: ClaimService = Depends(get_claim_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search Claim resources",
        extra={"event": "route.search_claims"},
    )
    return await _search(request, get_query(request), actor, claim_service)


@router.post(
    "/_search",
    operation_id="search_claims_post",
    summary="Search Claim resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_claims_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("claim", "read")),
    claim_service: ClaimService = Depends(get_claim_service),
):
    logger.info(
        "Search Claim resources (POST _search)",
        extra={"event": "route.search_claims_post"},
    )
    return await _search(request, await post_query(request), actor, claim_service)


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{claim_id}",
    operation_id="get_claim_by_id",
    summary="Retrieve a Claim resource by public claim_id",
    description=(
        "Scoped to the caller's own org — get_claim_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_claim(
    request: Request,
    claim_id: int = Path(..., ge=1, description="Public claim identifier."),
    actor: AuthUser = Depends(require_permission("claim", "read")),
    claim_service: ClaimService = Depends(get_claim_service),
):
    logger.info(
        "Retrieve a Claim resource by public claim_id",
        extra={
            "event": "route.get_claim_by_id",
            "claim_id": claim_id,
        },
    )
    claim = await claim_service.get_claim_scoped(claim_id, actor.org_id)
    return fhir_response(claim_service._to_fhir(claim))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{claim_id}",
    operation_id="patch_claim",
    summary="Update a Claim resource",
    description=(
        "The request body is a partial FHIR R4 Claim (merge-patch on top-level elements). "
        "Only supplied elements are written; omitted elements are left unchanged. A supplied list "
        "(identifier, related, careTeam, supportingInfo, diagnosis, procedure, insurance, item) "
        "atomically replaces the stored entries - there is no way to change a single item - a "
        "supplied `type`, `patient`, `provider`, `payee` or `total` replaces the whole value, "
        "and `null` clears an optional element. Scoped to the caller's own org — patch_claim() "
        "raises NotFoundError (404, not 403 — avoids leaking that a claim with this id exists "
        "in another org) if actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_claim(
    payload: ClaimPatchSchema,
    request: Request,
    claim_id: int = Path(..., ge=1, description="Public claim identifier."),
    actor: AuthUser = Depends(require_permission("claim", "update")),
    claim_service: ClaimService = Depends(get_claim_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_claim()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a Claim resource",
        extra={
            "event": "route.patch_claim",
            "claim_id": claim_id,
        },
    )
    log_payload(logger, "claim.patch.payload", payload)
    updated = await claim_service.patch_claim(
        claim_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(claim_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{claim_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_claim",
    summary="Delete a Claim resource",
    description=(
        "Permanently deletes the Claim and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "claim exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_claim(
    claim_id: int = Path(..., ge=1, description="Public claim identifier."),
    actor: AuthUser = Depends(require_permission("claim", "delete")),
    claim_service: ClaimService = Depends(get_claim_service),
):
    """delete_claim() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a Claim resource",
        extra={
            "event": "route.delete_claim",
            "claim_id": claim_id,
        },
    )
    await claim_service.delete_claim(claim_id, org_id=actor.org_id)
