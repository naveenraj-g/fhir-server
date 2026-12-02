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
from app.di.dependencies.contract import get_contract_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.contract.search import contract_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.contract import (
    ContractCreateSchema,
    ContractPatchSchema,
)
from app.services.contract import ContractService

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

# Contract always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_contract",
    summary="Create a new Contract resource",
    description=(
        "Records a contract - a legal or policy agreement between parties: its status, "
        "the subjects it concerns, the authority and domain behind it, the terms, who "
        "signed it and the documents that bind it. The request body is a FHIR R4 Contract "
        "resource (camelCase, nested datatypes - https://www.hl7.org/fhir/R4/contract.html); "
        "every supplied element is stored as sent. **The server only stores the contract: "
        "it does not evaluate terms, enforce them or check signatures.** The body is "
        "checked against base FHIR R4: any valid R4 element is accepted (server-managed "
        "`id`/`meta` are ignored); a key that is not FHIR at all is rejected with 422. "
        "Every relative `Type/<id>` to a resource of this server is rejected with 422 if "
        "it does not exist in the caller org; an absolute URL or a logical reference is "
        "stored as sent. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_contract(
    payload: ContractCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("contract", "create")),
    contract_service: ContractService = Depends(get_contract_service),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new Contract resource",
        extra={"event": "route.create_contract"},
    )
    log_payload(logger, "contract.create.payload", payload)
    contract = await contract_service.create_contract(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        contract_service._to_fhir(contract),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# Contract search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = contract_search()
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
    contract_service: ContractService,
):
    search_url, fhir_base = search_urls(request, "search_contracts")
    (
        search_request,
        rows,
        total,
        included,
    ) = await contract_service.search_contracts(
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
    operation_id="search_contracts",
    summary="Search Contract resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_contracts(
    request: Request,
    actor: AuthUser = Depends(require_permission("contract", "read")),
    contract_service: ContractService = Depends(get_contract_service),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search Contract resources",
        extra={"event": "route.search_contracts"},
    )
    return await _search(request, get_query(request), actor, contract_service)


@router.post(
    "/_search",
    operation_id="search_contracts_post",
    summary="Search Contract resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_contracts_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("contract", "read")),
    contract_service: ContractService = Depends(get_contract_service),
):
    logger.info(
        "Search Contract resources (POST _search)",
        extra={"event": "route.search_contracts_post"},
    )
    return await _search(request, await post_query(request), actor, contract_service)


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{contract_id}",
    operation_id="get_contract_by_id",
    summary="Retrieve a Contract resource by public contract_id",
    description=(
        "Scoped to the caller's own org — get_contract_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_contract(
    request: Request,
    contract_id: int = Path(..., ge=1, description="Public contract identifier."),
    actor: AuthUser = Depends(require_permission("contract", "read")),
    contract_service: ContractService = Depends(get_contract_service),
):
    logger.info(
        "Retrieve a Contract resource by public contract_id",
        extra={
            "event": "route.get_contract_by_id",
            "contract_id": contract_id,
        },
    )
    contract = await contract_service.get_contract_scoped(contract_id, actor.org_id)
    return fhir_response(contract_service._to_fhir(contract))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{contract_id}",
    operation_id="patch_contract",
    summary="Update a Contract resource",
    description=(
        "The request body is a partial FHIR R4 Contract (merge-patch on top-level "
        "elements). Only supplied elements are written; omitted elements are left "
        "unchanged. A supplied list (subject, authority, term, signer) atomically "
        "replaces the stored entries, and `null` clears an element. Scoped to the "
        "own org of the caller - patch_contract() raises NotFoundError (404, not 403 "
        "- avoids leaking that a contract with this id exists in another org) if "
        "actor.org_id does not match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_contract(
    payload: ContractPatchSchema,
    request: Request,
    contract_id: int = Path(..., ge=1, description="Public contract identifier."),
    actor: AuthUser = Depends(require_permission("contract", "update")),
    contract_service: ContractService = Depends(get_contract_service),
):
    """updated_by comes from the verified JWT (actor.sub); patch_contract()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a Contract resource",
        extra={
            "event": "route.patch_contract",
            "contract_id": contract_id,
        },
    )
    log_payload(logger, "contract.patch.payload", payload)
    updated = await contract_service.patch_contract(
        contract_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(contract_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{contract_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_contract",
    summary="Delete a Contract resource",
    description=(
        "Permanently deletes the Contract and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "contract exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_contract(
    contract_id: int = Path(..., ge=1, description="Public contract identifier."),
    actor: AuthUser = Depends(require_permission("contract", "delete")),
    contract_service: ContractService = Depends(get_contract_service),
):
    """delete_contract() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a Contract resource",
        extra={
            "event": "route.delete_contract",
            "contract_id": contract_id,
        },
    )
    await contract_service.delete_contract(contract_id, org_id=actor.org_id)
