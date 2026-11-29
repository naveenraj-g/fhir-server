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
from app.di.dependencies.coverage_eligibility_response import (
    get_coverage_eligibility_response_service,
)
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.coverage_eligibility_response.search import (
    coverage_eligibility_response_search,
)
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.coverage_eligibility_response import (
    CoverageEligibilityResponseCreateSchema,
    CoverageEligibilityResponsePatchSchema,
)
from app.services.coverage_eligibility_response import (
    CoverageEligibilityResponseService,
)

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

# CoverageEligibilityResponse always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_coverage_eligibility_response",
    summary="Create a new CoverageEligibilityResponse resource",
    description=(
        "Records a coverage eligibility response - an insurer's answer to an eligibility "
        "request: its outcome and disposition, whether the cover is in force and the benefits "
        "per item. The request body is a FHIR R4 CoverageEligibilityResponse resource "
        "(camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/coverageeligibilityresponse.html); every supplied element "
        "is stored as sent. `status`, `purpose`, `patient`, `created`, `request`, `outcome` and "
        "`insurer` are required. The body is checked against base FHIR R4: any valid R4 element "
        "is accepted (server-managed `id`/`meta` are ignored); a key that is not FHIR at all is "
        "rejected with 422. Every relative `Type/<id>` to a resource of this server is rejected "
        "with 422 if it does not exist in the caller's org; an absolute URL or a logical "
        "reference is stored as sent. This stores the response; the server does not work out "
        "eligibility itself. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_coverage_eligibility_response(
    payload: CoverageEligibilityResponseCreateSchema,
    request: Request,
    actor: AuthUser = Depends(
        require_permission("coverage_eligibility_response", "create")
    ),
    coverage_eligibility_response_service: CoverageEligibilityResponseService = Depends(
        get_coverage_eligibility_response_service
    ),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new CoverageEligibilityResponse resource",
        extra={"event": "route.create_coverage_eligibility_response"},
    )
    log_payload(logger, "coverage_eligibility_response.create.payload", payload)
    coverage_eligibility_response = await coverage_eligibility_response_service.create_coverage_eligibility_response(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        coverage_eligibility_response_service._to_fhir(coverage_eligibility_response),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# CoverageEligibilityResponse search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = coverage_eligibility_response_search()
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
    coverage_eligibility_response_service: CoverageEligibilityResponseService,
):
    search_url, fhir_base = search_urls(
        request, "search_coverage_eligibility_responses"
    )
    (
        search_request,
        rows,
        total,
        included,
    ) = await coverage_eligibility_response_service.search_coverage_eligibility_responses(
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
    operation_id="search_coverage_eligibility_responses",
    summary="Search CoverageEligibilityResponse resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_coverage_eligibility_responses(
    request: Request,
    actor: AuthUser = Depends(
        require_permission("coverage_eligibility_response", "read")
    ),
    coverage_eligibility_response_service: CoverageEligibilityResponseService = Depends(
        get_coverage_eligibility_response_service
    ),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search CoverageEligibilityResponse resources",
        extra={"event": "route.search_coverage_eligibility_responses"},
    )
    return await _search(
        request, get_query(request), actor, coverage_eligibility_response_service
    )


@router.post(
    "/_search",
    operation_id="search_coverage_eligibility_responses_post",
    summary="Search CoverageEligibilityResponse resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_coverage_eligibility_responses_post(
    request: Request,
    actor: AuthUser = Depends(
        require_permission("coverage_eligibility_response", "read")
    ),
    coverage_eligibility_response_service: CoverageEligibilityResponseService = Depends(
        get_coverage_eligibility_response_service
    ),
):
    logger.info(
        "Search CoverageEligibilityResponse resources (POST _search)",
        extra={"event": "route.search_coverage_eligibility_responses_post"},
    )
    return await _search(
        request, await post_query(request), actor, coverage_eligibility_response_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{coverage_eligibility_response_id}",
    operation_id="get_coverage_eligibility_response_by_id",
    summary="Retrieve a CoverageEligibilityResponse resource by public coverage_eligibility_response_id",
    description=(
        "Scoped to the caller's own org — get_coverage_eligibility_response_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_coverage_eligibility_response(
    request: Request,
    coverage_eligibility_response_id: int = Path(
        ..., ge=1, description="Public coverage eligibility response identifier."
    ),
    actor: AuthUser = Depends(
        require_permission("coverage_eligibility_response", "read")
    ),
    coverage_eligibility_response_service: CoverageEligibilityResponseService = Depends(
        get_coverage_eligibility_response_service
    ),
):
    logger.info(
        "Retrieve a CoverageEligibilityResponse resource by public coverage_eligibility_response_id",
        extra={
            "event": "route.get_coverage_eligibility_response_by_id",
            "coverage_eligibility_response_id": coverage_eligibility_response_id,
        },
    )
    coverage_eligibility_response = await coverage_eligibility_response_service.get_coverage_eligibility_response_scoped(
        coverage_eligibility_response_id, actor.org_id
    )
    return fhir_response(
        coverage_eligibility_response_service._to_fhir(coverage_eligibility_response)
    )


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{coverage_eligibility_response_id}",
    operation_id="patch_coverage_eligibility_response",
    summary="Update a CoverageEligibilityResponse resource",
    description=(
        "The request body is a partial FHIR R4 CoverageEligibilityResponse (merge-patch on "
        "top-level elements). Only supplied elements are written; omitted elements are left "
        "unchanged. A supplied list (identifier, purpose, insurance, error) "
        "atomically replaces the stored entries, a supplied `patient`, `request`, `insurer` or "
        "`servicedPeriod` replaces the whole value, and `null` clears an optional element. "
        "Scoped to the caller's own org — patch_coverage_eligibility_response() raises "
        "NotFoundError (404, not 403 — avoids leaking that a response with this id exists in "
        "another org) if actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_coverage_eligibility_response(
    payload: CoverageEligibilityResponsePatchSchema,
    request: Request,
    coverage_eligibility_response_id: int = Path(
        ..., ge=1, description="Public coverage eligibility response identifier."
    ),
    actor: AuthUser = Depends(
        require_permission("coverage_eligibility_response", "update")
    ),
    coverage_eligibility_response_service: CoverageEligibilityResponseService = Depends(
        get_coverage_eligibility_response_service
    ),
):
    """updated_by comes from the verified JWT (actor.sub); patch_coverage_eligibility_response()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a CoverageEligibilityResponse resource",
        extra={
            "event": "route.patch_coverage_eligibility_response",
            "coverage_eligibility_response_id": coverage_eligibility_response_id,
        },
    )
    log_payload(logger, "coverage_eligibility_response.patch.payload", payload)
    updated = (
        await coverage_eligibility_response_service.patch_coverage_eligibility_response(
            coverage_eligibility_response_id,
            payload,
            actor.sub,
            org_id=actor.org_id,
            body=await request.json(),
        )
    )
    return fhir_response(coverage_eligibility_response_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{coverage_eligibility_response_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_coverage_eligibility_response",
    summary="Delete a CoverageEligibilityResponse resource",
    description=(
        "Permanently deletes the CoverageEligibilityResponse and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "coverage_eligibility_response exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_coverage_eligibility_response(
    coverage_eligibility_response_id: int = Path(
        ..., ge=1, description="Public coverage eligibility response identifier."
    ),
    actor: AuthUser = Depends(
        require_permission("coverage_eligibility_response", "delete")
    ),
    coverage_eligibility_response_service: CoverageEligibilityResponseService = Depends(
        get_coverage_eligibility_response_service
    ),
):
    """delete_coverage_eligibility_response() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a CoverageEligibilityResponse resource",
        extra={
            "event": "route.delete_coverage_eligibility_response",
            "coverage_eligibility_response_id": coverage_eligibility_response_id,
        },
    )
    await coverage_eligibility_response_service.delete_coverage_eligibility_response(
        coverage_eligibility_response_id, org_id=actor.org_id
    )
