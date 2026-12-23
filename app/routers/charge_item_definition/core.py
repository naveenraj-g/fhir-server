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
from app.di.dependencies.charge_item_definition import (
    get_charge_item_definition_service,
)
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.charge_item_definition.search import charge_item_definition_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.charge_item_definition import (
    ChargeItemDefinitionCreateSchema,
    ChargeItemDefinitionPatchSchema,
)
from app.services.charge_item_definition import ChargeItemDefinitionService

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

# ChargeItemDefinition always responds with FHIR R5 JSON, whatever the Accept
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
    operation_id="create_charge_item_definition",
    summary="Create a new ChargeItemDefinition resource",
    description=(
        "Records a charge item definition - the rules for pricing a charge: which codes and "
        "products it covers, when it applies and its price components (base price, surcharges, "
        "discounts, taxes). This resource is served in **FHIR R5**, unlike the rest of the "
        "server (R4). The request body is a FHIR R5 ChargeItemDefinition resource "
        "(camelCase, nested datatypes - "
        "https://hl7.org/fhir/R5/chargeitemdefinition.html); every supplied element is "
        "stored as sent. `status` is required; every price component needs a `type`. "
        "`instance` names what the definition is the template for: a Medication, Substance, "
        "Device, DeviceDefinition, ActivityDefinition, PlanDefinition or HealthcareService "
        "(any other type is rejected with 422). The body is checked against base FHIR R5: any "
        "valid R5 element is accepted (server-managed `id`/`meta` are ignored); a key that is "
        "not FHIR R5 at all - including R4-only elements such as the top-level "
        "`effectivePeriod` - is rejected with 422. Every relative `Type/<id>` to a resource of "
        "this server is rejected with 422 if it does not exist in the caller's org; an absolute "
        "URL, a logical reference or a canonical string is stored as sent. This stores the "
        "definition only; the server does not evaluate its rules or price anything. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_charge_item_definition(
    payload: ChargeItemDefinitionCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("charge_item_definition", "create")),
    charge_item_definition_service: ChargeItemDefinitionService = Depends(
        get_charge_item_definition_service
    ),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new ChargeItemDefinition resource",
        extra={"event": "route.create_charge_item_definition"},
    )
    log_payload(logger, "charge_item_definition.create.payload", payload)
    charge_item_definition = (
        await charge_item_definition_service.create_charge_item_definition(
            payload, actor.org_id, actor.sub, body=await request.json()
        )
    )
    return fhir_response(
        charge_item_definition_service._to_fhir(charge_item_definition),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR search (https://hl7.org/fhir/R5/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# ChargeItemDefinition search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = charge_item_definition_search()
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
    charge_item_definition_service: ChargeItemDefinitionService,
):
    search_url, fhir_base = search_urls(request, "search_charge_item_definitions")
    (
        search_request,
        rows,
        total,
        included,
    ) = await charge_item_definition_service.search_charge_item_definitions(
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
    operation_id="search_charge_item_definitions",
    summary="Search ChargeItemDefinition resources (FHIR search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_charge_item_definitions(
    request: Request,
    actor: AuthUser = Depends(require_permission("charge_item_definition", "read")),
    charge_item_definition_service: ChargeItemDefinitionService = Depends(
        get_charge_item_definition_service
    ),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search ChargeItemDefinition resources",
        extra={"event": "route.search_charge_item_definitions"},
    )
    return await _search(
        request, get_query(request), actor, charge_item_definition_service
    )


@router.post(
    "/_search",
    operation_id="search_charge_item_definitions_post",
    summary="Search ChargeItemDefinition resources (FHIR search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (`POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_charge_item_definitions_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("charge_item_definition", "read")),
    charge_item_definition_service: ChargeItemDefinitionService = Depends(
        get_charge_item_definition_service
    ),
):
    logger.info(
        "Search ChargeItemDefinition resources (POST _search)",
        extra={"event": "route.search_charge_item_definitions_post"},
    )
    return await _search(
        request, await post_query(request), actor, charge_item_definition_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{charge_item_definition_id}",
    operation_id="get_charge_item_definition_by_id",
    summary="Retrieve a ChargeItemDefinition resource by public charge_item_definition_id",
    description=(
        "Scoped to the caller's own org — get_charge_item_definition_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_charge_item_definition(
    request: Request,
    charge_item_definition_id: int = Path(
        ..., ge=1, description="Public charge item definition identifier."
    ),
    actor: AuthUser = Depends(require_permission("charge_item_definition", "read")),
    charge_item_definition_service: ChargeItemDefinitionService = Depends(
        get_charge_item_definition_service
    ),
):
    logger.info(
        "Retrieve a ChargeItemDefinition resource by public charge_item_definition_id",
        extra={
            "event": "route.get_charge_item_definition_by_id",
            "charge_item_definition_id": charge_item_definition_id,
        },
    )
    charge_item_definition = (
        await charge_item_definition_service.get_charge_item_definition_scoped(
            charge_item_definition_id, actor.org_id
        )
    )
    return fhir_response(
        charge_item_definition_service._to_fhir(charge_item_definition)
    )


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{charge_item_definition_id}",
    operation_id="patch_charge_item_definition",
    summary="Update a ChargeItemDefinition resource",
    description=(
        "The request body is a partial FHIR R5 ChargeItemDefinition (merge-patch on "
        "top-level elements). Only supplied elements are written; omitted elements are left "
        "unchanged. A supplied list (identifier, useContext, jurisdiction, instance, "
        "applicability, propertyGroup) atomically replaces the stored entries, a supplied "
        "`code` replaces the whole value, and `null` clears an optional "
        "element. Scoped to the caller's own org — patch_charge_item_definition() raises "
        "NotFoundError (404, not 403 — avoids leaking that a definition with this id exists "
        "in another org) if actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_charge_item_definition(
    payload: ChargeItemDefinitionPatchSchema,
    request: Request,
    charge_item_definition_id: int = Path(
        ..., ge=1, description="Public charge item definition identifier."
    ),
    actor: AuthUser = Depends(require_permission("charge_item_definition", "update")),
    charge_item_definition_service: ChargeItemDefinitionService = Depends(
        get_charge_item_definition_service
    ),
):
    """updated_by comes from the verified JWT (actor.sub); patch_charge_item_definition()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a ChargeItemDefinition resource",
        extra={
            "event": "route.patch_charge_item_definition",
            "charge_item_definition_id": charge_item_definition_id,
        },
    )
    log_payload(logger, "charge_item_definition.patch.payload", payload)
    updated = await charge_item_definition_service.patch_charge_item_definition(
        charge_item_definition_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(charge_item_definition_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{charge_item_definition_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_charge_item_definition",
    summary="Delete a ChargeItemDefinition resource",
    description=(
        "Permanently deletes the ChargeItemDefinition and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "charge_item_definition exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_charge_item_definition(
    charge_item_definition_id: int = Path(
        ..., ge=1, description="Public charge item definition identifier."
    ),
    actor: AuthUser = Depends(require_permission("charge_item_definition", "delete")),
    charge_item_definition_service: ChargeItemDefinitionService = Depends(
        get_charge_item_definition_service
    ),
):
    """delete_charge_item_definition() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a ChargeItemDefinition resource",
        extra={
            "event": "route.delete_charge_item_definition",
            "charge_item_definition_id": charge_item_definition_id,
        },
    )
    await charge_item_definition_service.delete_charge_item_definition(
        charge_item_definition_id, org_id=actor.org_id
    )
