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
from app.di.dependencies.audit_event import get_audit_event_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.audit_event.search import audit_event_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.audit_event import (
    AuditEventCreateSchema,
)
from app.services.audit_event import AuditEventService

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

# AuditEvent always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_audit_event",
    summary="Create a new AuditEvent resource",
    description=(
        "Records an audit event - a security-relevant event such as a login, a data access or a "
        "change: its type, action, outcome, the agents involved, the source that detected it and "
        "the entities touched. The request body is a FHIR R4 AuditEvent resource (camelCase, "
        "nested datatypes - https://www.hl7.org/fhir/R4/auditevent.html); every supplied element "
        "is stored as sent. `type`, `recorded`, `agent` (each with `requestor`) and `source` "
        "(with `observer`) are required. **Audit records are append-only: there is no update and "
        "no delete.** The server does not record audit events by itself. The body is checked "
        "against base FHIR R4: any valid R4 element is accepted (server-managed `id`/`meta` are "
        "ignored); a key that is not FHIR at all is rejected with 422. Every relative "
        "`Type/<id>` to a resource of this server is rejected with 422 if it does not exist in "
        "the caller's org; an absolute URL or a logical reference is stored as sent. "
        + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_audit_event(
    payload: AuditEventCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("audit_event", "create")),
    audit_event_service: AuditEventService = Depends(get_audit_event_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new AuditEvent resource",
        extra={"event": "route.create_audit_event"},
    )
    log_payload(logger, "audit_event.create.payload", payload)
    audit_event = await audit_event_service.create_audit_event(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        audit_event_service._to_fhir(audit_event),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# AuditEvent search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = audit_event_search()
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
    audit_event_service: AuditEventService,
):
    search_url, fhir_base = search_urls(request, "search_audit_events")
    (
        search_request,
        rows,
        total,
        included,
    ) = await audit_event_service.search_audit_events(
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
    operation_id="search_audit_events",
    summary="Search AuditEvent resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_audit_events(
    request: Request,
    actor: AuthUser = Depends(require_permission("audit_event", "read")),
    audit_event_service: AuditEventService = Depends(get_audit_event_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search AuditEvent resources",
        extra={"event": "route.search_audit_events"},
    )
    return await _search(request, get_query(request), actor, audit_event_service)


@router.post(
    "/_search",
    operation_id="search_audit_events_post",
    summary="Search AuditEvent resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_audit_events_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("audit_event", "read")),
    audit_event_service: AuditEventService = Depends(get_audit_event_service),
):
    logger.info(
        "Search AuditEvent resources (POST _search)",
        extra={"event": "route.search_audit_events_post"},
    )
    return await _search(request, await post_query(request), actor, audit_event_service)


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{audit_event_id}",
    operation_id="get_audit_event_by_id",
    summary="Retrieve an AuditEvent resource by public audit_event_id",
    description=(
        "Scoped to the caller's own org — get_audit_event_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_audit_event(
    request: Request,
    audit_event_id: int = Path(..., ge=1, description="Public audit_event identifier."),
    actor: AuthUser = Depends(require_permission("audit_event", "read")),
    audit_event_service: AuditEventService = Depends(get_audit_event_service),
):
    logger.info(
        "Retrieve an AuditEvent resource by public audit_event_id",
        extra={
            "event": "route.get_audit_event_by_id",
            "audit_event_id": audit_event_id,
        },
    )
    audit_event = await audit_event_service.get_audit_event_scoped(
        audit_event_id, actor.org_id
    )
    return fhir_response(audit_event_service._to_fhir(audit_event))
