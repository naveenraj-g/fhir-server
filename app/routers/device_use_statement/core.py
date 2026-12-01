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
from app.di.dependencies.device_use_statement import get_device_use_statement_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.device_use_statement.search import device_use_statement_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.device_use_statement import (
    DeviceUseStatementCreateSchema,
    DeviceUseStatementPatchSchema,
)
from app.services.device_use_statement import DeviceUseStatementService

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

# DeviceUseStatement always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_device_use_statement",
    summary="Create a new DeviceUseStatement resource",
    description=(
        "Records a device use statement - a report that a patient is using, has used or "
        "will use a medical device (a hearing aid, a pacemaker, a walking frame): which "
        "device, by whom, when and why. The request body is a FHIR R4 DeviceUseStatement "
        "resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/deviceusestatement.html); every supplied element is "
        "stored as sent. `status`, `subject` and `device` are required. The body is checked "
        "against base FHIR R4: any valid R4 element is accepted (server-managed `id`/`meta` "
        "are ignored); a key that is not FHIR at all is rejected with 422. Every relative "
        "`Type/<id>` to a resource of this server is rejected with 422 if it does not exist "
        "in the caller's org; an absolute URL or a logical reference is stored as sent. "
        + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_device_use_statement(
    payload: DeviceUseStatementCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("device_use_statement", "create")),
    device_use_statement_service: DeviceUseStatementService = Depends(
        get_device_use_statement_service
    ),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new DeviceUseStatement resource",
        extra={"event": "route.create_device_use_statement"},
    )
    log_payload(logger, "device_use_statement.create.payload", payload)
    device_use_statement = (
        await device_use_statement_service.create_device_use_statement(
            payload, actor.org_id, actor.sub, body=await request.json()
        )
    )
    return fhir_response(
        device_use_statement_service._to_fhir(device_use_statement),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# DeviceUseStatement search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = device_use_statement_search()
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
    device_use_statement_service: DeviceUseStatementService,
):
    search_url, fhir_base = search_urls(request, "search_device_use_statements")
    (
        search_request,
        rows,
        total,
        included,
    ) = await device_use_statement_service.search_device_use_statements(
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
    operation_id="search_device_use_statements",
    summary="Search DeviceUseStatement resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_device_use_statements(
    request: Request,
    actor: AuthUser = Depends(require_permission("device_use_statement", "read")),
    device_use_statement_service: DeviceUseStatementService = Depends(
        get_device_use_statement_service
    ),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search DeviceUseStatement resources",
        extra={"event": "route.search_device_use_statements"},
    )
    return await _search(
        request, get_query(request), actor, device_use_statement_service
    )


@router.post(
    "/_search",
    operation_id="search_device_use_statements_post",
    summary="Search DeviceUseStatement resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_device_use_statements_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("device_use_statement", "read")),
    device_use_statement_service: DeviceUseStatementService = Depends(
        get_device_use_statement_service
    ),
):
    logger.info(
        "Search DeviceUseStatement resources (POST _search)",
        extra={"event": "route.search_device_use_statements_post"},
    )
    return await _search(
        request, await post_query(request), actor, device_use_statement_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{device_use_statement_id}",
    operation_id="get_device_use_statement_by_id",
    summary="Retrieve a DeviceUseStatement resource by public device_use_statement_id",
    description=(
        "Scoped to the caller's own org — get_device_use_statement_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_device_use_statement(
    request: Request,
    device_use_statement_id: int = Path(
        ..., ge=1, description="Public device_use_statement identifier."
    ),
    actor: AuthUser = Depends(require_permission("device_use_statement", "read")),
    device_use_statement_service: DeviceUseStatementService = Depends(
        get_device_use_statement_service
    ),
):
    logger.info(
        "Retrieve a DeviceUseStatement resource by public device_use_statement_id",
        extra={
            "event": "route.get_device_use_statement_by_id",
            "device_use_statement_id": device_use_statement_id,
        },
    )
    device_use_statement = (
        await device_use_statement_service.get_device_use_statement_scoped(
            device_use_statement_id, actor.org_id
        )
    )
    return fhir_response(device_use_statement_service._to_fhir(device_use_statement))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{device_use_statement_id}",
    operation_id="patch_device_use_statement",
    summary="Update a DeviceUseStatement resource",
    description=(
        "The request body is a partial FHIR R4 DeviceUseStatement (merge-patch on "
        "top-level elements). Only supplied elements are written; omitted elements are left "
        "unchanged. A supplied list (identifier, basedOn, derivedFrom, reasonCode, "
        "reasonReference, note) atomically replaces the stored entries, a supplied reference, "
        "concept or `[x]` choice replaces the whole value (null the other choice of "
        "`timing[x]`), and `null` clears an element. Scoped to the caller's own org — "
        "patch_device_use_statement() raises NotFoundError (404, not 403 — avoids leaking "
        "that a statement with this id exists in another org) if actor.org_id doesn't "
        "match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_device_use_statement(
    payload: DeviceUseStatementPatchSchema,
    request: Request,
    device_use_statement_id: int = Path(
        ..., ge=1, description="Public device_use_statement identifier."
    ),
    actor: AuthUser = Depends(require_permission("device_use_statement", "update")),
    device_use_statement_service: DeviceUseStatementService = Depends(
        get_device_use_statement_service
    ),
):
    """updated_by comes from the verified JWT (actor.sub); patch_device_use_statement()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a DeviceUseStatement resource",
        extra={
            "event": "route.patch_device_use_statement",
            "device_use_statement_id": device_use_statement_id,
        },
    )
    log_payload(logger, "device_use_statement.patch.payload", payload)
    updated = await device_use_statement_service.patch_device_use_statement(
        device_use_statement_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(device_use_statement_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{device_use_statement_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_device_use_statement",
    summary="Delete a DeviceUseStatement resource",
    description=(
        "Permanently deletes the DeviceUseStatement and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "device_use_statement exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_device_use_statement(
    device_use_statement_id: int = Path(
        ..., ge=1, description="Public device_use_statement identifier."
    ),
    actor: AuthUser = Depends(require_permission("device_use_statement", "delete")),
    device_use_statement_service: DeviceUseStatementService = Depends(
        get_device_use_statement_service
    ),
):
    """delete_device_use_statement() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a DeviceUseStatement resource",
        extra={
            "event": "route.delete_device_use_statement",
            "device_use_statement_id": device_use_statement_id,
        },
    )
    await device_use_statement_service.delete_device_use_statement(
        device_use_statement_id, org_id=actor.org_id
    )
