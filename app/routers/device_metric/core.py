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
from app.di.dependencies.device_metric import get_device_metric_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.device_metric.search import device_metric_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.device_metric import (
    DeviceMetricCreateSchema,
    DeviceMetricPatchSchema,
)
from app.services.device_metric import DeviceMetricService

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

# DeviceMetric always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_device_metric",
    summary="Create a new DeviceMetric resource",
    description=(
        "Records a device metric - a measurement, setting or calculation capability of a "
        "medical device (an infusion pump's flow rate, a monitor's heart-rate channel): what "
        "it measures, its unit, the device it belongs to and its calibrations. The request "
        "body is a FHIR R4 DeviceMetric resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/devicemetric.html); every supplied element is stored as "
        "sent. `type` and `category` are required. The body is checked against base FHIR R4: "
        "any valid R4 element is accepted (server-managed `id`/`meta` are ignored); a key "
        "that is not FHIR at all is rejected with 422. Every relative `Type/<id>` to a "
        "resource of this server is rejected with 422 if it does not exist in the caller's "
        "org; an absolute URL or a logical reference is stored as sent. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_device_metric(
    payload: DeviceMetricCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("device_metric", "create")),
    device_metric_service: DeviceMetricService = Depends(get_device_metric_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new DeviceMetric resource",
        extra={"event": "route.create_device_metric"},
    )
    log_payload(logger, "device_metric.create.payload", payload)
    device_metric = await device_metric_service.create_device_metric(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        device_metric_service._to_fhir(device_metric),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# DeviceMetric search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = device_metric_search()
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
    device_metric_service: DeviceMetricService,
):
    search_url, fhir_base = search_urls(request, "search_device_metrics")
    (
        search_request,
        rows,
        total,
        included,
    ) = await device_metric_service.search_device_metrics(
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
    operation_id="search_device_metrics",
    summary="Search DeviceMetric resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_device_metrics(
    request: Request,
    actor: AuthUser = Depends(require_permission("device_metric", "read")),
    device_metric_service: DeviceMetricService = Depends(get_device_metric_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search DeviceMetric resources",
        extra={"event": "route.search_device_metrics"},
    )
    return await _search(request, get_query(request), actor, device_metric_service)


@router.post(
    "/_search",
    operation_id="search_device_metrics_post",
    summary="Search DeviceMetric resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_device_metrics_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("device_metric", "read")),
    device_metric_service: DeviceMetricService = Depends(get_device_metric_service),
):
    logger.info(
        "Search DeviceMetric resources (POST _search)",
        extra={"event": "route.search_device_metrics_post"},
    )
    return await _search(
        request, await post_query(request), actor, device_metric_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{device_metric_id}",
    operation_id="get_device_metric_by_id",
    summary="Retrieve a DeviceMetric resource by public device_metric_id",
    description=(
        "Scoped to the caller's own org — get_device_metric_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_device_metric(
    request: Request,
    device_metric_id: int = Path(
        ..., ge=1, description="Public device_metric identifier."
    ),
    actor: AuthUser = Depends(require_permission("device_metric", "read")),
    device_metric_service: DeviceMetricService = Depends(get_device_metric_service),
):
    logger.info(
        "Retrieve a DeviceMetric resource by public device_metric_id",
        extra={
            "event": "route.get_device_metric_by_id",
            "device_metric_id": device_metric_id,
        },
    )
    device_metric = await device_metric_service.get_device_metric_scoped(
        device_metric_id, actor.org_id
    )
    return fhir_response(device_metric_service._to_fhir(device_metric))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{device_metric_id}",
    operation_id="patch_device_metric",
    summary="Update a DeviceMetric resource",
    description=(
        "The request body is a partial FHIR R4 DeviceMetric (merge-patch on top-level "
        "elements). Only supplied elements are written; omitted elements are left unchanged. "
        "A supplied list (identifier, calibration) atomically replaces the stored entries, a "
        "supplied reference or concept replaces the whole value, and `null` clears an "
        "element. Scoped to the caller's own org — patch_device_metric() raises "
        "NotFoundError (404, not 403 — avoids leaking that a metric with this id exists in "
        "another org) if actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_device_metric(
    payload: DeviceMetricPatchSchema,
    request: Request,
    device_metric_id: int = Path(
        ..., ge=1, description="Public device_metric identifier."
    ),
    actor: AuthUser = Depends(require_permission("device_metric", "update")),
    device_metric_service: DeviceMetricService = Depends(get_device_metric_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_device_metric()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a DeviceMetric resource",
        extra={
            "event": "route.patch_device_metric",
            "device_metric_id": device_metric_id,
        },
    )
    log_payload(logger, "device_metric.patch.payload", payload)
    updated = await device_metric_service.patch_device_metric(
        device_metric_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(device_metric_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{device_metric_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_device_metric",
    summary="Delete a DeviceMetric resource",
    description=(
        "Permanently deletes the DeviceMetric and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "device_metric exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_device_metric(
    device_metric_id: int = Path(
        ..., ge=1, description="Public device_metric identifier."
    ),
    actor: AuthUser = Depends(require_permission("device_metric", "delete")),
    device_metric_service: DeviceMetricService = Depends(get_device_metric_service),
):
    """delete_device_metric() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a DeviceMetric resource",
        extra={
            "event": "route.delete_device_metric",
            "device_metric_id": device_metric_id,
        },
    )
    await device_metric_service.delete_device_metric(
        device_metric_id, org_id=actor.org_id
    )
