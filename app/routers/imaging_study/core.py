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
from app.di.dependencies.imaging_study import get_imaging_study_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.imaging_study.search import imaging_study_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.imaging_study import (
    ImagingStudyCreateSchema,
    ImagingStudyPatchSchema,
)
from app.services.imaging_study import ImagingStudyService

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

# ImagingStudy always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_imaging_study",
    summary="Create a new ImagingStudy resource",
    description=(
        "Records an imaging study - the content of a DICOM study: its subject, context, "
        "order, referrer and interpreters, and the series and instances it holds. The request "
        "body is a FHIR R4 ImagingStudy resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/imagingstudy.html); every supplied element is stored as "
        "sent. `status` and `subject` are required; every series needs a `uid` and a "
        "`modality`, and every instance a `uid` and a `sopClass`. The server stores the "
        "description only: it holds no images. The body is checked against base FHIR R4: any "
        "valid R4 element is accepted (server-managed `id`/`meta` are ignored); a key that is "
        "not FHIR at all is rejected with 422. Every relative `Type/<id>` to a resource of "
        "this server, at any depth, is rejected with 422 if it does not exist in the caller's "
        "org; an absolute URL or a logical reference is stored as sent. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_imaging_study(
    payload: ImagingStudyCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("imaging_study", "create")),
    imaging_study_service: ImagingStudyService = Depends(get_imaging_study_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new ImagingStudy resource",
        extra={"event": "route.create_imaging_study"},
    )
    log_payload(logger, "imaging_study.create.payload", payload)
    imaging_study = await imaging_study_service.create_imaging_study(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        imaging_study_service._to_fhir(imaging_study),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# ImagingStudy search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = imaging_study_search()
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
    imaging_study_service: ImagingStudyService,
):
    search_url, fhir_base = search_urls(request, "search_imaging_studies")
    (
        search_request,
        rows,
        total,
        included,
    ) = await imaging_study_service.search_imaging_studies(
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
    operation_id="search_imaging_studies",
    summary="Search ImagingStudy resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_imaging_studies(
    request: Request,
    actor: AuthUser = Depends(require_permission("imaging_study", "read")),
    imaging_study_service: ImagingStudyService = Depends(get_imaging_study_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search ImagingStudy resources",
        extra={"event": "route.search_imaging_studies"},
    )
    return await _search(request, get_query(request), actor, imaging_study_service)


@router.post(
    "/_search",
    operation_id="search_imaging_studies_post",
    summary="Search ImagingStudy resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_imaging_studies_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("imaging_study", "read")),
    imaging_study_service: ImagingStudyService = Depends(get_imaging_study_service),
):
    logger.info(
        "Search ImagingStudy resources (POST _search)",
        extra={"event": "route.search_imaging_studies_post"},
    )
    return await _search(
        request, await post_query(request), actor, imaging_study_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{imaging_study_id}",
    operation_id="get_imaging_study_by_id",
    summary="Retrieve a ImagingStudy resource by public imaging_study_id",
    description=(
        "Scoped to the caller's own org — get_imaging_study_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_imaging_study(
    request: Request,
    imaging_study_id: int = Path(
        ..., ge=1, description="Public imaging_study identifier."
    ),
    actor: AuthUser = Depends(require_permission("imaging_study", "read")),
    imaging_study_service: ImagingStudyService = Depends(get_imaging_study_service),
):
    logger.info(
        "Retrieve a ImagingStudy resource by public imaging_study_id",
        extra={
            "event": "route.get_imaging_study_by_id",
            "imaging_study_id": imaging_study_id,
        },
    )
    imaging_study = await imaging_study_service.get_imaging_study_scoped(
        imaging_study_id, actor.org_id
    )
    return fhir_response(imaging_study_service._to_fhir(imaging_study))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{imaging_study_id}",
    operation_id="patch_imaging_study",
    summary="Update a ImagingStudy resource",
    description=(
        "The request body is a partial FHIR R4 ImagingStudy (merge-patch on top-level "
        "elements). Only supplied elements are written; omitted elements are left unchanged. A "
        "supplied list (identifier, basedOn, interpreter, endpoint, reasonCode, series, ...) "
        "atomically replaces the stored entries, a supplied reference replaces the whole "
        "value, and `null` clears an element. Scoped to the caller's own org — "
        "patch_imaging_study() raises NotFoundError (404, not 403 — avoids leaking that a "
        "study with this id exists in another org) if actor.org_id doesn't match. "
        + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_imaging_study(
    payload: ImagingStudyPatchSchema,
    request: Request,
    imaging_study_id: int = Path(
        ..., ge=1, description="Public imaging_study identifier."
    ),
    actor: AuthUser = Depends(require_permission("imaging_study", "update")),
    imaging_study_service: ImagingStudyService = Depends(get_imaging_study_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_imaging_study()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a ImagingStudy resource",
        extra={
            "event": "route.patch_imaging_study",
            "imaging_study_id": imaging_study_id,
        },
    )
    log_payload(logger, "imaging_study.patch.payload", payload)
    updated = await imaging_study_service.patch_imaging_study(
        imaging_study_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(imaging_study_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{imaging_study_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_imaging_study",
    summary="Delete a ImagingStudy resource",
    description=(
        "Permanently deletes the ImagingStudy and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "imaging_study exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_imaging_study(
    imaging_study_id: int = Path(
        ..., ge=1, description="Public imaging_study identifier."
    ),
    actor: AuthUser = Depends(require_permission("imaging_study", "delete")),
    imaging_study_service: ImagingStudyService = Depends(get_imaging_study_service),
):
    """delete_imaging_study() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a ImagingStudy resource",
        extra={
            "event": "route.delete_imaging_study",
            "imaging_study_id": imaging_study_id,
        },
    )
    await imaging_study_service.delete_imaging_study(
        imaging_study_id, org_id=actor.org_id
    )
