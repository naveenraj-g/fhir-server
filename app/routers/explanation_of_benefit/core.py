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
from app.di.dependencies.explanation_of_benefit import (
    get_explanation_of_benefit_service,
)
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.explanation_of_benefit.search import explanation_of_benefit_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.explanation_of_benefit import (
    ExplanationOfBenefitCreateSchema,
    ExplanationOfBenefitPatchSchema,
)
from app.services.explanation_of_benefit import ExplanationOfBenefitService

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

# ExplanationOfBenefit always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_explanation_of_benefit",
    summary="Create a new ExplanationOfBenefit resource",
    description=(
        "Records an explanation of benefit - the combined claim and adjudication a patient is "
        "shown: the patient, insurer, provider and coverage, the diagnoses and procedures, the "
        "items with their amounts and adjudication, the totals and the payment. The request "
        "body is a FHIR R4 ExplanationOfBenefit resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/explanationofbenefit.html); every supplied element is "
        "stored as sent. `status`, `type`, `use`, `patient`, `created`, `insurer`, "
        "`provider`, `outcome` and `insurance` are required. The body is checked against base "
        "FHIR R4: any valid R4 element is accepted (server-managed `id`/`meta` are ignored); a "
        "key that is not FHIR at all is rejected with 422. Every relative `Type/<id>` to a "
        "resource of this server is rejected with 422 if it does not exist in the caller's "
        "org; an absolute URL or a logical reference is stored as sent. This stores the "
        "record only; the server adjudicates nothing, calculates no totals and pays nothing. "
        + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_explanation_of_benefit(
    payload: ExplanationOfBenefitCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("explanation_of_benefit", "create")),
    explanation_of_benefit_service: ExplanationOfBenefitService = Depends(
        get_explanation_of_benefit_service
    ),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new ExplanationOfBenefit resource",
        extra={"event": "route.create_explanation_of_benefit"},
    )
    log_payload(logger, "explanation_of_benefit.create.payload", payload)
    explanation_of_benefit = (
        await explanation_of_benefit_service.create_explanation_of_benefit(
            payload, actor.org_id, actor.sub, body=await request.json()
        )
    )
    return fhir_response(
        explanation_of_benefit_service._to_fhir(explanation_of_benefit),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# ExplanationOfBenefit search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = explanation_of_benefit_search()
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
    explanation_of_benefit_service: ExplanationOfBenefitService,
):
    search_url, fhir_base = search_urls(request, "search_explanation_of_benefits")
    (
        search_request,
        rows,
        total,
        included,
    ) = await explanation_of_benefit_service.search_explanation_of_benefits(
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
    operation_id="search_explanation_of_benefits",
    summary="Search ExplanationOfBenefit resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_explanation_of_benefits(
    request: Request,
    actor: AuthUser = Depends(require_permission("explanation_of_benefit", "read")),
    explanation_of_benefit_service: ExplanationOfBenefitService = Depends(
        get_explanation_of_benefit_service
    ),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search ExplanationOfBenefit resources",
        extra={"event": "route.search_explanation_of_benefits"},
    )
    return await _search(
        request, get_query(request), actor, explanation_of_benefit_service
    )


@router.post(
    "/_search",
    operation_id="search_explanation_of_benefits_post",
    summary="Search ExplanationOfBenefit resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_explanation_of_benefits_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("explanation_of_benefit", "read")),
    explanation_of_benefit_service: ExplanationOfBenefitService = Depends(
        get_explanation_of_benefit_service
    ),
):
    logger.info(
        "Search ExplanationOfBenefit resources (POST _search)",
        extra={"event": "route.search_explanation_of_benefits_post"},
    )
    return await _search(
        request, await post_query(request), actor, explanation_of_benefit_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{explanation_of_benefit_id}",
    operation_id="get_explanation_of_benefit_by_id",
    summary="Retrieve an ExplanationOfBenefit resource by public explanation_of_benefit_id",
    description=(
        "Scoped to the caller's own org — get_explanation_of_benefit_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_explanation_of_benefit(
    request: Request,
    explanation_of_benefit_id: int = Path(
        ..., ge=1, description="Public explanation_of_benefit identifier."
    ),
    actor: AuthUser = Depends(require_permission("explanation_of_benefit", "read")),
    explanation_of_benefit_service: ExplanationOfBenefitService = Depends(
        get_explanation_of_benefit_service
    ),
):
    logger.info(
        "Retrieve an ExplanationOfBenefit resource by public explanation_of_benefit_id",
        extra={
            "event": "route.get_explanation_of_benefit_by_id",
            "explanation_of_benefit_id": explanation_of_benefit_id,
        },
    )
    explanation_of_benefit = (
        await explanation_of_benefit_service.get_explanation_of_benefit_scoped(
            explanation_of_benefit_id, actor.org_id
        )
    )
    return fhir_response(
        explanation_of_benefit_service._to_fhir(explanation_of_benefit)
    )


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{explanation_of_benefit_id}",
    operation_id="patch_explanation_of_benefit",
    summary="Update an ExplanationOfBenefit resource",
    description=(
        "The request body is a partial FHIR R4 ExplanationOfBenefit (merge-patch on "
        "top-level elements). Only supplied elements are written; omitted elements are left "
        "unchanged. A supplied list (identifier, careTeam, insurance, item, total, ...) "
        "atomically replaces the stored entries, a supplied `patient`, `claim`, `provider`, "
        "`payee` or `payment` replaces the whole value, and `null` clears an optional element. "
        "Scoped to the caller's own org — patch_explanation_of_benefit() raises NotFoundError "
        "(404, not 403 — avoids leaking that a record with this id exists in another org) if "
        "actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_explanation_of_benefit(
    payload: ExplanationOfBenefitPatchSchema,
    request: Request,
    explanation_of_benefit_id: int = Path(
        ..., ge=1, description="Public explanation_of_benefit identifier."
    ),
    actor: AuthUser = Depends(require_permission("explanation_of_benefit", "update")),
    explanation_of_benefit_service: ExplanationOfBenefitService = Depends(
        get_explanation_of_benefit_service
    ),
):
    """updated_by comes from the verified JWT (actor.sub); patch_explanation_of_benefit()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update an ExplanationOfBenefit resource",
        extra={
            "event": "route.patch_explanation_of_benefit",
            "explanation_of_benefit_id": explanation_of_benefit_id,
        },
    )
    log_payload(logger, "explanation_of_benefit.patch.payload", payload)
    updated = await explanation_of_benefit_service.patch_explanation_of_benefit(
        explanation_of_benefit_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(explanation_of_benefit_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{explanation_of_benefit_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_explanation_of_benefit",
    summary="Delete an ExplanationOfBenefit resource",
    description=(
        "Permanently deletes the ExplanationOfBenefit and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "explanation_of_benefit exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_explanation_of_benefit(
    explanation_of_benefit_id: int = Path(
        ..., ge=1, description="Public explanation_of_benefit identifier."
    ),
    actor: AuthUser = Depends(require_permission("explanation_of_benefit", "delete")),
    explanation_of_benefit_service: ExplanationOfBenefitService = Depends(
        get_explanation_of_benefit_service
    ),
):
    """delete_explanation_of_benefit() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete an ExplanationOfBenefit resource",
        extra={
            "event": "route.delete_explanation_of_benefit",
            "explanation_of_benefit_id": explanation_of_benefit_id,
        },
    )
    await explanation_of_benefit_service.delete_explanation_of_benefit(
        explanation_of_benefit_id, org_id=actor.org_id
    )
