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
from app.di.dependencies.research_subject import get_research_subject_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.research_subject.search import research_subject_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.research_subject import (
    ResearchSubjectCreateSchema,
    ResearchSubjectPatchSchema,
)
from app.services.research_subject import ResearchSubjectService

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

# ResearchSubject always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_research_subject",
    summary="Create a new ResearchSubject resource",
    description=(
        "Records a research subject - a participant (a Patient) in a research study, "
        "with the study, the status of the participation, its period, the assigned and "
        "actual arm and the consent. The request body is a FHIR R4 ResearchSubject "
        "resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/researchsubject.html); every supplied element is "
        "stored as sent. `status`, `study` and `individual` are required. The server only "
        "stores the record: it screens, randomizes and enrolls nobody. The body is checked "
        "against base FHIR R4: any valid R4 element is accepted (server-managed `id`/`meta` "
        "are ignored); a key that is not FHIR at all is rejected with 422. Every relative "
        "`Type/<id>` to a resource of this server is rejected with 422 if it does not exist "
        "in the caller's org; an absolute URL or a logical reference is stored as sent. "
        + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_research_subject(
    payload: ResearchSubjectCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("research_subject", "create")),
    research_subject_service: ResearchSubjectService = Depends(
        get_research_subject_service
    ),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new ResearchSubject resource",
        extra={"event": "route.create_research_subject"},
    )
    log_payload(logger, "research_subject.create.payload", payload)
    research_subject = await research_subject_service.create_research_subject(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        research_subject_service._to_fhir(research_subject),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# ResearchSubject search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = research_subject_search()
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
    research_subject_service: ResearchSubjectService,
):
    search_url, fhir_base = search_urls(request, "search_research_subjects")
    (
        search_request,
        rows,
        total,
        included,
    ) = await research_subject_service.search_research_subjects(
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
    operation_id="search_research_subjects",
    summary="Search ResearchSubject resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_research_subjects(
    request: Request,
    actor: AuthUser = Depends(require_permission("research_subject", "read")),
    research_subject_service: ResearchSubjectService = Depends(
        get_research_subject_service
    ),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search ResearchSubject resources",
        extra={"event": "route.search_research_subjects"},
    )
    return await _search(request, get_query(request), actor, research_subject_service)


@router.post(
    "/_search",
    operation_id="search_research_subjects_post",
    summary="Search ResearchSubject resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_research_subjects_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("research_subject", "read")),
    research_subject_service: ResearchSubjectService = Depends(
        get_research_subject_service
    ),
):
    logger.info(
        "Search ResearchSubject resources (POST _search)",
        extra={"event": "route.search_research_subjects_post"},
    )
    return await _search(
        request, await post_query(request), actor, research_subject_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{research_subject_id}",
    operation_id="get_research_subject_by_id",
    summary="Retrieve a ResearchSubject resource by public research_subject_id",
    description=(
        "Scoped to the caller's own org — get_research_subject_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_research_subject(
    request: Request,
    research_subject_id: int = Path(
        ..., ge=1, description="Public research_subject identifier."
    ),
    actor: AuthUser = Depends(require_permission("research_subject", "read")),
    research_subject_service: ResearchSubjectService = Depends(
        get_research_subject_service
    ),
):
    logger.info(
        "Retrieve a ResearchSubject resource by public research_subject_id",
        extra={
            "event": "route.get_research_subject_by_id",
            "research_subject_id": research_subject_id,
        },
    )
    research_subject = await research_subject_service.get_research_subject_scoped(
        research_subject_id, actor.org_id
    )
    return fhir_response(research_subject_service._to_fhir(research_subject))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{research_subject_id}",
    operation_id="patch_research_subject",
    summary="Update a ResearchSubject resource",
    description=(
        "The request body is a partial FHIR R4 ResearchSubject (merge-patch on "
        "top-level elements). Only supplied elements are written; omitted elements are "
        "left unchanged. A supplied list (identifier) atomically replaces the stored "
        "entries, a supplied reference replaces the whole value, and `null` clears an "
        "element. Scoped to the caller's own org — patch_research_subject() raises "
        "NotFoundError (404, not 403 — avoids leaking that a research subject with this id "
        "exists in another org) if actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_research_subject(
    payload: ResearchSubjectPatchSchema,
    request: Request,
    research_subject_id: int = Path(
        ..., ge=1, description="Public research_subject identifier."
    ),
    actor: AuthUser = Depends(require_permission("research_subject", "update")),
    research_subject_service: ResearchSubjectService = Depends(
        get_research_subject_service
    ),
):
    """updated_by comes from the verified JWT (actor.sub); patch_research_subject()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a ResearchSubject resource",
        extra={
            "event": "route.patch_research_subject",
            "research_subject_id": research_subject_id,
        },
    )
    log_payload(logger, "research_subject.patch.payload", payload)
    updated = await research_subject_service.patch_research_subject(
        research_subject_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(research_subject_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{research_subject_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_research_subject",
    summary="Delete a ResearchSubject resource",
    description=(
        "Permanently deletes the ResearchSubject and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "research_subject exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_research_subject(
    research_subject_id: int = Path(
        ..., ge=1, description="Public research_subject identifier."
    ),
    actor: AuthUser = Depends(require_permission("research_subject", "delete")),
    research_subject_service: ResearchSubjectService = Depends(
        get_research_subject_service
    ),
):
    """delete_research_subject() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a ResearchSubject resource",
        extra={
            "event": "route.delete_research_subject",
            "research_subject_id": research_subject_id,
        },
    )
    await research_subject_service.delete_research_subject(
        research_subject_id, org_id=actor.org_id
    )
