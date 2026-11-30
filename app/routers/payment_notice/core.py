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
from app.di.dependencies.payment_notice import get_payment_notice_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.payment_notice.search import payment_notice_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.payment_notice import (
    PaymentNoticeCreateSchema,
    PaymentNoticePatchSchema,
)
from app.services.payment_notice import PaymentNoticeService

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

# PaymentNotice always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_payment_notice",
    summary="Create a new PaymentNotice resource",
    description=(
        "Records a payment notice - the status of a payment for goods and services: the "
        "request and response it pays for, the payment, the payee, the recipient and the "
        "amount. The request body is a FHIR R4 PaymentNotice resource (camelCase, nested "
        "datatypes - https://www.hl7.org/fhir/R4/paymentnotice.html); every supplied element is "
        "stored as sent. `status`, `created`, `payment`, `recipient` and `amount` are required. "
        "The server only stores the notice: it makes and reconciles no payment. The body is "
        "checked against base FHIR R4: any valid R4 element is accepted (server-managed "
        "`id`/`meta` are ignored); a key that is not FHIR at all is rejected with 422. Every "
        "relative `Type/<id>` to a resource of this server is rejected with 422 if it does not "
        "exist in the caller's org; an absolute URL or a logical reference is stored as sent. "
        + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_payment_notice(
    payload: PaymentNoticeCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("payment_notice", "create")),
    payment_notice_service: PaymentNoticeService = Depends(get_payment_notice_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new PaymentNotice resource",
        extra={"event": "route.create_payment_notice"},
    )
    log_payload(logger, "payment_notice.create.payload", payload)
    payment_notice = await payment_notice_service.create_payment_notice(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        payment_notice_service._to_fhir(payment_notice),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# PaymentNotice search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = payment_notice_search()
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
    payment_notice_service: PaymentNoticeService,
):
    search_url, fhir_base = search_urls(request, "search_payment_notices")
    (
        search_request,
        rows,
        total,
        included,
    ) = await payment_notice_service.search_payment_notices(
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
    operation_id="search_payment_notices",
    summary="Search PaymentNotice resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_payment_notices(
    request: Request,
    actor: AuthUser = Depends(require_permission("payment_notice", "read")),
    payment_notice_service: PaymentNoticeService = Depends(get_payment_notice_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search PaymentNotice resources",
        extra={"event": "route.search_payment_notices"},
    )
    return await _search(request, get_query(request), actor, payment_notice_service)


@router.post(
    "/_search",
    operation_id="search_payment_notices_post",
    summary="Search PaymentNotice resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_payment_notices_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("payment_notice", "read")),
    payment_notice_service: PaymentNoticeService = Depends(get_payment_notice_service),
):
    logger.info(
        "Search PaymentNotice resources (POST _search)",
        extra={"event": "route.search_payment_notices_post"},
    )
    return await _search(
        request, await post_query(request), actor, payment_notice_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{payment_notice_id}",
    operation_id="get_payment_notice_by_id",
    summary="Retrieve a PaymentNotice resource by public payment_notice_id",
    description=(
        "Scoped to the caller's own org — get_payment_notice_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_payment_notice(
    request: Request,
    payment_notice_id: int = Path(
        ..., ge=1, description="Public payment_notice identifier."
    ),
    actor: AuthUser = Depends(require_permission("payment_notice", "read")),
    payment_notice_service: PaymentNoticeService = Depends(get_payment_notice_service),
):
    logger.info(
        "Retrieve a PaymentNotice resource by public payment_notice_id",
        extra={
            "event": "route.get_payment_notice_by_id",
            "payment_notice_id": payment_notice_id,
        },
    )
    payment_notice = await payment_notice_service.get_payment_notice_scoped(
        payment_notice_id, actor.org_id
    )
    return fhir_response(payment_notice_service._to_fhir(payment_notice))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{payment_notice_id}",
    operation_id="patch_payment_notice",
    summary="Update a PaymentNotice resource",
    description=(
        "The request body is a partial FHIR R4 PaymentNotice (merge-patch on top-level "
        "elements). Only supplied elements are written; omitted elements are left unchanged. A "
        "supplied `identifier` list atomically replaces the stored entries, a supplied "
        "reference, `amount` or `paymentStatus` replaces the whole value, and `null` clears an "
        "element. Scoped to the caller's own org — patch_payment_notice() raises NotFoundError "
        "(404, not 403 — avoids leaking that a notice with this id exists in another org) if "
        "actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_payment_notice(
    payload: PaymentNoticePatchSchema,
    request: Request,
    payment_notice_id: int = Path(
        ..., ge=1, description="Public payment_notice identifier."
    ),
    actor: AuthUser = Depends(require_permission("payment_notice", "update")),
    payment_notice_service: PaymentNoticeService = Depends(get_payment_notice_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_payment_notice()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a PaymentNotice resource",
        extra={
            "event": "route.patch_payment_notice",
            "payment_notice_id": payment_notice_id,
        },
    )
    log_payload(logger, "payment_notice.patch.payload", payload)
    updated = await payment_notice_service.patch_payment_notice(
        payment_notice_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(payment_notice_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{payment_notice_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_payment_notice",
    summary="Delete a PaymentNotice resource",
    description=(
        "Permanently deletes the PaymentNotice and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "payment_notice exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_payment_notice(
    payment_notice_id: int = Path(
        ..., ge=1, description="Public payment_notice identifier."
    ),
    actor: AuthUser = Depends(require_permission("payment_notice", "delete")),
    payment_notice_service: PaymentNoticeService = Depends(get_payment_notice_service),
):
    """delete_payment_notice() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a PaymentNotice resource",
        extra={
            "event": "route.delete_payment_notice",
            "payment_notice_id": payment_notice_id,
        },
    )
    await payment_notice_service.delete_payment_notice(
        payment_notice_id, org_id=actor.org_id
    )
