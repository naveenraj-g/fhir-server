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
from app.di.dependencies.research_study import get_research_study_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.research_study.search import research_study_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.research_study import (
    ResearchStudyCreateSchema,
    ResearchStudyPatchSchema,
)
from app.services.research_study import ResearchStudyService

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

# ResearchStudy always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_research_study",
    summary="Create a new ResearchStudy resource",
    description=(
        "Records a research study - a process where a researcher or organization plans "
        "and then executes a series of steps intended to increase the field of "
        "healthcare-related knowledge, with its protocol, sponsor, principal investigator, "
        "sites, enrollment, arms and objectives. The request body is a FHIR R4 "
        "ResearchStudy resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/researchstudy.html); every supplied element is stored "
        "as sent. `status` is required. The server only stores the study: it enrolls "
        "nobody and runs nothing. The body is checked against base FHIR R4: any valid R4 "
        "element is accepted (server-managed `id`/`meta` are ignored); a key that is not "
        "FHIR at all is rejected with 422. Every relative `Type/<id>` to a resource of this "
        "server is rejected with 422 if it does not exist in the caller's org; an absolute "
        "URL or a logical reference is stored as sent. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_research_study(
    payload: ResearchStudyCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("research_study", "create")),
    research_study_service: ResearchStudyService = Depends(get_research_study_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new ResearchStudy resource",
        extra={"event": "route.create_research_study"},
    )
    log_payload(logger, "research_study.create.payload", payload)
    research_study = await research_study_service.create_research_study(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        research_study_service._to_fhir(research_study),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# ResearchStudy search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = research_study_search()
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
    research_study_service: ResearchStudyService,
):
    search_url, fhir_base = search_urls(request, "search_research_studies")
    (
        search_request,
        rows,
        total,
        included,
    ) = await research_study_service.search_research_studies(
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
    operation_id="search_research_studies",
    summary="Search ResearchStudy resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_research_studies(
    request: Request,
    actor: AuthUser = Depends(require_permission("research_study", "read")),
    research_study_service: ResearchStudyService = Depends(get_research_study_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search ResearchStudy resources",
        extra={"event": "route.search_research_studies"},
    )
    return await _search(request, get_query(request), actor, research_study_service)


@router.post(
    "/_search",
    operation_id="search_research_studies_post",
    summary="Search ResearchStudy resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_research_studies_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("research_study", "read")),
    research_study_service: ResearchStudyService = Depends(get_research_study_service),
):
    logger.info(
        "Search ResearchStudy resources (POST _search)",
        extra={"event": "route.search_research_studies_post"},
    )
    return await _search(
        request, await post_query(request), actor, research_study_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{research_study_id}",
    operation_id="get_research_study_by_id",
    summary="Retrieve a ResearchStudy resource by public research_study_id",
    description=(
        "Scoped to the caller's own org — get_research_study_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_research_study(
    request: Request,
    research_study_id: int = Path(
        ..., ge=1, description="Public research_study identifier."
    ),
    actor: AuthUser = Depends(require_permission("research_study", "read")),
    research_study_service: ResearchStudyService = Depends(get_research_study_service),
):
    logger.info(
        "Retrieve a ResearchStudy resource by public research_study_id",
        extra={
            "event": "route.get_research_study_by_id",
            "research_study_id": research_study_id,
        },
    )
    research_study = await research_study_service.get_research_study_scoped(
        research_study_id, actor.org_id
    )
    return fhir_response(research_study_service._to_fhir(research_study))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{research_study_id}",
    operation_id="patch_research_study",
    summary="Update a ResearchStudy resource",
    description=(
        "The request body is a partial FHIR R4 ResearchStudy (merge-patch on top-level "
        "elements). Only supplied elements are written; omitted elements are left "
        "unchanged. A supplied list (identifier, protocol, partOf, category, focus, "
        "keyword, location, site, arm, ...) atomically replaces the stored entries, a "
        "supplied reference replaces the whole value, and `null` clears an element. Scoped "
        "to the caller's own org — patch_research_study() raises NotFoundError (404, not "
        "403 — avoids leaking that a research study with this id exists in another org) "
        "if actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_research_study(
    payload: ResearchStudyPatchSchema,
    request: Request,
    research_study_id: int = Path(
        ..., ge=1, description="Public research_study identifier."
    ),
    actor: AuthUser = Depends(require_permission("research_study", "update")),
    research_study_service: ResearchStudyService = Depends(get_research_study_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_research_study()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a ResearchStudy resource",
        extra={
            "event": "route.patch_research_study",
            "research_study_id": research_study_id,
        },
    )
    log_payload(logger, "research_study.patch.payload", payload)
    updated = await research_study_service.patch_research_study(
        research_study_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(research_study_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{research_study_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_research_study",
    summary="Delete a ResearchStudy resource",
    description=(
        "Permanently deletes the ResearchStudy and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "research_study exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_research_study(
    research_study_id: int = Path(
        ..., ge=1, description="Public research_study identifier."
    ),
    actor: AuthUser = Depends(require_permission("research_study", "delete")),
    research_study_service: ResearchStudyService = Depends(get_research_study_service),
):
    """delete_research_study() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a ResearchStudy resource",
        extra={
            "event": "route.delete_research_study",
            "research_study_id": research_study_id,
        },
    )
    await research_study_service.delete_research_study(
        research_study_id, org_id=actor.org_id
    )
