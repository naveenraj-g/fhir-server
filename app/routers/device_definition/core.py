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
from app.di.dependencies.device_definition import get_device_definition_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.device_definition.search import device_definition_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.device_definition import (
    DeviceDefinitionCreateSchema,
    DeviceDefinitionPatchSchema,
)
from app.services.device_definition import DeviceDefinitionService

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

# DeviceDefinition always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_device_definition",
    summary="Create a new DeviceDefinition resource",
    description=(
        "Records a device definition - the catalogue entry for a kind of device (an infusion pump "
        "model, a glucometer): its UDI device identifiers, manufacturer, names, model number, "
        "type, capabilities, properties, safety classification, packaging and the parent "
        "definition it is a part of. A Device is one physical instance of it. The request "
        "body is a FHIR R4 DeviceDefinition resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/devicedefinition.html); every supplied element is stored as "
        "sent. R4 requires no top-level element (a UDI identifier needs its `deviceIdentifier`, "
        "`issuer` and `jurisdiction`, a name its `name` and `type`). The body is checked against base FHIR R4: "
        "any valid R4 element is accepted (server-managed `id`/`meta` are ignored); a key "
        "that is not FHIR at all is rejected with 422. Every relative `Type/<id>` to a "
        "resource of this server is rejected with 422 if it does not exist in the caller's "
        "org; an absolute URL or a logical reference is stored as sent. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_device_definition(
    payload: DeviceDefinitionCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("device_definition", "create")),
    device_definition_service: DeviceDefinitionService = Depends(
        get_device_definition_service
    ),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new DeviceDefinition resource",
        extra={"event": "route.create_device_definition"},
    )
    log_payload(logger, "device_definition.create.payload", payload)
    device_definition = await device_definition_service.create_device_definition(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        device_definition_service._to_fhir(device_definition),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# DeviceDefinition search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = device_definition_search()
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
    device_definition_service: DeviceDefinitionService,
):
    search_url, fhir_base = search_urls(request, "search_device_definitions")
    (
        search_request,
        rows,
        total,
        included,
    ) = await device_definition_service.search_device_definitions(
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
    operation_id="search_device_definitions",
    summary="Search DeviceDefinition resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_device_definitions(
    request: Request,
    actor: AuthUser = Depends(require_permission("device_definition", "read")),
    device_definition_service: DeviceDefinitionService = Depends(
        get_device_definition_service
    ),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search DeviceDefinition resources",
        extra={"event": "route.search_device_definitions"},
    )
    return await _search(request, get_query(request), actor, device_definition_service)


@router.post(
    "/_search",
    operation_id="search_device_definitions_post",
    summary="Search DeviceDefinition resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_device_definitions_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("device_definition", "read")),
    device_definition_service: DeviceDefinitionService = Depends(
        get_device_definition_service
    ),
):
    logger.info(
        "Search DeviceDefinition resources (POST _search)",
        extra={"event": "route.search_device_definitions_post"},
    )
    return await _search(
        request, await post_query(request), actor, device_definition_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{device_definition_id}",
    operation_id="get_device_definition_by_id",
    summary="Retrieve a DeviceDefinition resource by public device_definition_id",
    description=(
        "Scoped to the caller's own org — get_device_definition_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_device_definition(
    request: Request,
    device_definition_id: int = Path(
        ..., ge=1, description="Public device_definition identifier."
    ),
    actor: AuthUser = Depends(require_permission("device_definition", "read")),
    device_definition_service: DeviceDefinitionService = Depends(
        get_device_definition_service
    ),
):
    logger.info(
        "Retrieve a DeviceDefinition resource by public device_definition_id",
        extra={
            "event": "route.get_device_definition_by_id",
            "device_definition_id": device_definition_id,
        },
    )
    device_definition = await device_definition_service.get_device_definition_scoped(
        device_definition_id, actor.org_id
    )
    return fhir_response(device_definition_service._to_fhir(device_definition))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{device_definition_id}",
    operation_id="patch_device_definition",
    summary="Update a DeviceDefinition resource",
    description=(
        "The request body is a partial FHIR R4 DeviceDefinition (merge-patch on top-level "
        "elements). Only supplied elements are written; omitted elements are left unchanged. "
        "A supplied list (identifier, udiDeviceIdentifier, deviceName, capability, property) atomically replaces the stored entries, a "
        "supplied reference or concept replaces the whole value, and `null` clears an "
        "element. Scoped to the caller's own org — patch_device_definition() raises "
        "NotFoundError (404, not 403 — avoids leaking that a device definition with this id exists in "
        "another org) if actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_device_definition(
    payload: DeviceDefinitionPatchSchema,
    request: Request,
    device_definition_id: int = Path(
        ..., ge=1, description="Public device_definition identifier."
    ),
    actor: AuthUser = Depends(require_permission("device_definition", "update")),
    device_definition_service: DeviceDefinitionService = Depends(
        get_device_definition_service
    ),
):
    """updated_by comes from the verified JWT (actor.sub); patch_device_definition()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a DeviceDefinition resource",
        extra={
            "event": "route.patch_device_definition",
            "device_definition_id": device_definition_id,
        },
    )
    log_payload(logger, "device_definition.patch.payload", payload)
    updated = await device_definition_service.patch_device_definition(
        device_definition_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(device_definition_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{device_definition_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_device_definition",
    summary="Delete a DeviceDefinition resource",
    description=(
        "Permanently deletes the DeviceDefinition and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "device_definition exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_device_definition(
    device_definition_id: int = Path(
        ..., ge=1, description="Public device_definition identifier."
    ),
    actor: AuthUser = Depends(require_permission("device_definition", "delete")),
    device_definition_service: DeviceDefinitionService = Depends(
        get_device_definition_service
    ),
):
    """delete_device_definition() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a DeviceDefinition resource",
        extra={
            "event": "route.delete_device_definition",
            "device_definition_id": device_definition_id,
        },
    )
    await device_definition_service.delete_device_definition(
        device_definition_id, org_id=actor.org_id
    )
