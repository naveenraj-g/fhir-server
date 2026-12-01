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
from app.di.dependencies.vision_prescription import get_vision_prescription_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.vision_prescription.search import vision_prescription_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.vision_prescription import (
    VisionPrescriptionCreateSchema,
    VisionPrescriptionPatchSchema,
)
from app.services.vision_prescription import VisionPrescriptionService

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

# VisionPrescription always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_vision_prescription",
    summary="Create a new VisionPrescription resource",
    description=(
        "Records a vision prescription - an authorization to supply glasses or contact "
        "lenses to a patient: who prescribed them, when, and the lens specification for each "
        "eye. The request body is a FHIR R4 VisionPrescription resource (camelCase, nested "
        "datatypes - https://www.hl7.org/fhir/R4/visionprescription.html); every supplied "
        "element is stored as sent. R4 requires `status`, `created`, `patient`, "
        "`dateWritten`, `prescriber` and `lensSpecification`; the built-in validator checks "
        "only `patient`, `prescriber` and "
        "`lensSpecification`, and no `status` code. The server only stores the "
        "prescription: it dispenses nothing. The body is checked against base FHIR R4: any "
        "valid R4 element is accepted (server-managed `id`/`meta` are ignored); a key that "
        "is not FHIR at all is rejected with 422. Every relative `Type/<id>` to a resource "
        "of this server is rejected with 422 if it does not exist in the caller's org; an "
        "absolute URL or a logical reference is stored as sent. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_vision_prescription(
    payload: VisionPrescriptionCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("vision_prescription", "create")),
    vision_prescription_service: VisionPrescriptionService = Depends(
        get_vision_prescription_service
    ),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new VisionPrescription resource",
        extra={"event": "route.create_vision_prescription"},
    )
    log_payload(logger, "vision_prescription.create.payload", payload)
    vision_prescription = await vision_prescription_service.create_vision_prescription(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        vision_prescription_service._to_fhir(vision_prescription),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# VisionPrescription search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = vision_prescription_search()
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
    vision_prescription_service: VisionPrescriptionService,
):
    search_url, fhir_base = search_urls(request, "search_vision_prescriptions")
    (
        search_request,
        rows,
        total,
        included,
    ) = await vision_prescription_service.search_vision_prescriptions(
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
    operation_id="search_vision_prescriptions",
    summary="Search VisionPrescription resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_vision_prescriptions(
    request: Request,
    actor: AuthUser = Depends(require_permission("vision_prescription", "read")),
    vision_prescription_service: VisionPrescriptionService = Depends(
        get_vision_prescription_service
    ),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search VisionPrescription resources",
        extra={"event": "route.search_vision_prescriptions"},
    )
    return await _search(
        request, get_query(request), actor, vision_prescription_service
    )


@router.post(
    "/_search",
    operation_id="search_vision_prescriptions_post",
    summary="Search VisionPrescription resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_vision_prescriptions_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("vision_prescription", "read")),
    vision_prescription_service: VisionPrescriptionService = Depends(
        get_vision_prescription_service
    ),
):
    logger.info(
        "Search VisionPrescription resources (POST _search)",
        extra={"event": "route.search_vision_prescriptions_post"},
    )
    return await _search(
        request, await post_query(request), actor, vision_prescription_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{vision_prescription_id}",
    operation_id="get_vision_prescription_by_id",
    summary="Retrieve a VisionPrescription resource by public vision_prescription_id",
    description=(
        "Scoped to the caller's own org — get_vision_prescription_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_vision_prescription(
    request: Request,
    vision_prescription_id: int = Path(
        ..., ge=1, description="Public vision_prescription identifier."
    ),
    actor: AuthUser = Depends(require_permission("vision_prescription", "read")),
    vision_prescription_service: VisionPrescriptionService = Depends(
        get_vision_prescription_service
    ),
):
    logger.info(
        "Retrieve a VisionPrescription resource by public vision_prescription_id",
        extra={
            "event": "route.get_vision_prescription_by_id",
            "vision_prescription_id": vision_prescription_id,
        },
    )
    vision_prescription = (
        await vision_prescription_service.get_vision_prescription_scoped(
            vision_prescription_id, actor.org_id
        )
    )
    return fhir_response(vision_prescription_service._to_fhir(vision_prescription))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{vision_prescription_id}",
    operation_id="patch_vision_prescription",
    summary="Update a VisionPrescription resource",
    description=(
        "The request body is a partial FHIR R4 VisionPrescription (merge-patch on "
        "top-level elements). Only supplied elements are written; omitted elements are left "
        "unchanged. A supplied list (identifier, lensSpecification) atomically replaces the "
        "stored entries, a supplied reference replaces the whole value, and `null` clears an "
        "element. Scoped to the caller's own org — patch_vision_prescription() raises "
        "NotFoundError (404, not 403 — avoids leaking that a prescription with this id "
        "exists in another org) if actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_vision_prescription(
    payload: VisionPrescriptionPatchSchema,
    request: Request,
    vision_prescription_id: int = Path(
        ..., ge=1, description="Public vision_prescription identifier."
    ),
    actor: AuthUser = Depends(require_permission("vision_prescription", "update")),
    vision_prescription_service: VisionPrescriptionService = Depends(
        get_vision_prescription_service
    ),
):
    """updated_by comes from the verified JWT (actor.sub); patch_vision_prescription()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a VisionPrescription resource",
        extra={
            "event": "route.patch_vision_prescription",
            "vision_prescription_id": vision_prescription_id,
        },
    )
    log_payload(logger, "vision_prescription.patch.payload", payload)
    updated = await vision_prescription_service.patch_vision_prescription(
        vision_prescription_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(vision_prescription_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{vision_prescription_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_vision_prescription",
    summary="Delete a VisionPrescription resource",
    description=(
        "Permanently deletes the VisionPrescription and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "vision_prescription exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_vision_prescription(
    vision_prescription_id: int = Path(
        ..., ge=1, description="Public vision_prescription identifier."
    ),
    actor: AuthUser = Depends(require_permission("vision_prescription", "delete")),
    vision_prescription_service: VisionPrescriptionService = Depends(
        get_vision_prescription_service
    ),
):
    """delete_vision_prescription() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a VisionPrescription resource",
        extra={
            "event": "route.delete_vision_prescription",
            "vision_prescription_id": vision_prescription_id,
        },
    )
    await vision_prescription_service.delete_vision_prescription(
        vision_prescription_id, org_id=actor.org_id
    )
