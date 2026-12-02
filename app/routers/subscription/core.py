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
from app.di.dependencies.subscription import get_subscription_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.subscription.search import subscription_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.subscription import (
    SubscriptionCreateSchema,
    SubscriptionPatchSchema,
)
from app.services.subscription import SubscriptionService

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

# Subscription always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_subscription",
    summary="Create a new Subscription resource",
    description=(
        "Records a subscription - a request for a channel (rest-hook, websocket, "
        "email, sms or message) to be notified when a resource matching the search "
        "`criteria` changes. The request body is a FHIR R4 Subscription resource "
        "(camelCase, nested datatypes - https://www.hl7.org/fhir/R4/subscription.html); "
        "every supplied element is stored as sent. `status`, `reason`, `criteria` and "
        "`channel` (with its `type`) are required. **The server only stores the "
        "subscription: it evaluates no criteria and sends no notification.** Channel "
        "headers are stored and returned as sent, so do not put secrets in them. The body "
        "is checked against base FHIR R4: any valid R4 element is accepted (server-managed "
        "`id`/`meta` are ignored); a key that is not FHIR at all is rejected with 422. "
        + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_subscription(
    payload: SubscriptionCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("subscription", "create")),
    subscription_service: SubscriptionService = Depends(get_subscription_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new Subscription resource",
        extra={"event": "route.create_subscription"},
    )
    log_payload(logger, "subscription.create.payload", payload)
    subscription = await subscription_service.create_subscription(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        subscription_service._to_fhir(subscription),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# Subscription search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = subscription_search()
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
    subscription_service: SubscriptionService,
):
    search_url, fhir_base = search_urls(request, "search_subscriptions")
    (
        search_request,
        rows,
        total,
        included,
    ) = await subscription_service.search_subscriptions(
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
    operation_id="search_subscriptions",
    summary="Search Subscription resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_subscriptions(
    request: Request,
    actor: AuthUser = Depends(require_permission("subscription", "read")),
    subscription_service: SubscriptionService = Depends(get_subscription_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search Subscription resources",
        extra={"event": "route.search_subscriptions"},
    )
    return await _search(request, get_query(request), actor, subscription_service)


@router.post(
    "/_search",
    operation_id="search_subscriptions_post",
    summary="Search Subscription resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_subscriptions_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("subscription", "read")),
    subscription_service: SubscriptionService = Depends(get_subscription_service),
):
    logger.info(
        "Search Subscription resources (POST _search)",
        extra={"event": "route.search_subscriptions_post"},
    )
    return await _search(
        request, await post_query(request), actor, subscription_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{subscription_id}",
    operation_id="get_subscription_by_id",
    summary="Retrieve a Subscription resource by public subscription_id",
    description=(
        "Scoped to the caller's own org — get_subscription_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_subscription(
    request: Request,
    subscription_id: int = Path(
        ..., ge=1, description="Public subscription identifier."
    ),
    actor: AuthUser = Depends(require_permission("subscription", "read")),
    subscription_service: SubscriptionService = Depends(get_subscription_service),
):
    logger.info(
        "Retrieve a Subscription resource by public subscription_id",
        extra={
            "event": "route.get_subscription_by_id",
            "subscription_id": subscription_id,
        },
    )
    subscription = await subscription_service.get_subscription_scoped(
        subscription_id, actor.org_id
    )
    return fhir_response(subscription_service._to_fhir(subscription))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{subscription_id}",
    operation_id="patch_subscription",
    summary="Update a Subscription resource",
    description=(
        "The request body is a partial FHIR R4 Subscription (merge-patch on "
        "top-level elements). Only supplied elements are written; omitted elements are "
        "left unchanged. A supplied list (contact) atomically replaces the stored entries, "
        "a supplied object (such as `channel`) replaces the whole value, and `null` clears "
        "an element. Scoped to the caller's own org — patch_subscription() raises "
        "NotFoundError (404, not 403 — avoids leaking that a subscription with this id "
        "exists in another org) if actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_subscription(
    payload: SubscriptionPatchSchema,
    request: Request,
    subscription_id: int = Path(
        ..., ge=1, description="Public subscription identifier."
    ),
    actor: AuthUser = Depends(require_permission("subscription", "update")),
    subscription_service: SubscriptionService = Depends(get_subscription_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_subscription()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a Subscription resource",
        extra={
            "event": "route.patch_subscription",
            "subscription_id": subscription_id,
        },
    )
    log_payload(logger, "subscription.patch.payload", payload)
    updated = await subscription_service.patch_subscription(
        subscription_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(subscription_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{subscription_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_subscription",
    summary="Delete a Subscription resource",
    description=(
        "Permanently deletes the Subscription and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "subscription exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_subscription(
    subscription_id: int = Path(
        ..., ge=1, description="Public subscription identifier."
    ),
    actor: AuthUser = Depends(require_permission("subscription", "delete")),
    subscription_service: SubscriptionService = Depends(get_subscription_service),
):
    """delete_subscription() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a Subscription resource",
        extra={
            "event": "route.delete_subscription",
            "subscription_id": subscription_id,
        },
    )
    await subscription_service.delete_subscription(subscription_id, org_id=actor.org_id)
