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
from app.di.dependencies.document_manifest import get_document_manifest_service
from app.fhir.search.openapi import search_description, search_parameters
from app.repository.document_manifest.search import document_manifest_search
from app.routers._fhir_search import (
    get_query,
    post_query,
    search_urls,
    searchset_response,
    strict_handling,
)
from app.schemas.document_manifest import (
    DocumentManifestCreateSchema,
    DocumentManifestPatchSchema,
)
from app.services.document_manifest import DocumentManifestService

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

# DocumentManifest always responds with FHIR R4 JSON, whatever the Accept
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
    operation_id="create_document_manifest",
    summary="Create a new DocumentManifest resource",
    description=(
        "Records a document manifest - a collection of documents compiled for a "
        "purpose (a discharge pack, a referral bundle): its status, type, subject, "
        "authors, recipients, the items it lists and anything related to it. The request "
        "body is a FHIR R4 DocumentManifest resource (camelCase, nested datatypes - "
        "https://www.hl7.org/fhir/R4/documentmanifest.html); every supplied element is "
        "stored as sent. `status` and at least one `content` reference are required. "
        "**The server only stores the manifest: it assembles no documents, delivers "
        "nothing to the recipients and does not check that the items are documents.** "
        "The body is checked against base FHIR R4: any valid R4 element is accepted "
        "(server-managed `id`/`meta` are ignored); a key that is not FHIR at all is "
        "rejected with 422. Every relative `Type/<id>` to a resource of this server is "
        "rejected with 422 if it does not exist in the caller's org; an absolute URL or "
        "a logical reference is stored as sent. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_201, **_ERR_VALIDATION},
)
async def create_document_manifest(
    payload: DocumentManifestCreateSchema,
    request: Request,
    actor: AuthUser = Depends(require_permission("document_manifest", "create")),
    document_manifest_service: DocumentManifestService = Depends(
        get_document_manifest_service
    ),
):
    """org_id and created_by both come from the verified JWT (actor.org_id /
    actor.sub) — org_id is not a request body field at all, and an org-less
    token is rejected outright (403)."""
    logger.info(
        "Create a new DocumentManifest resource",
        extra={"event": "route.create_document_manifest"},
    )
    log_payload(logger, "document_manifest.create.payload", payload)
    document_manifest = await document_manifest_service.create_document_manifest(
        payload, actor.org_id, actor.sub, body=await request.json()
    )
    return fhir_response(
        document_manifest_service._to_fhir(document_manifest),
        status_code=status.HTTP_201_CREATED,
    )


# ── Search ─────────────────────────────────────────────────────────────────
# FHIR R4 search (https://www.hl7.org/fhir/R4/search.html). Query
# parameters are read raw from the request — FHIR parameter names carry
# modifiers (`name:exact`), chains and repeat for AND, none of which fit
# FastAPI's per-name Query() declarations — and validated against the
# DocumentManifest search registry. The OpenAPI parameter list is generated
# from that same registry.

_SEARCH_REGISTRY = document_manifest_search()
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
    document_manifest_service: DocumentManifestService,
):
    search_url, fhir_base = search_urls(request, "search_document_manifests")
    (
        search_request,
        rows,
        total,
        included,
    ) = await document_manifest_service.search_document_manifests(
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
    operation_id="search_document_manifests",
    summary="Search DocumentManifest resources (FHIR R4 search)",
    description=_SEARCH_DESCRIPTION,
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS},
)
async def search_document_manifests(
    request: Request,
    actor: AuthUser = Depends(require_permission("document_manifest", "read")),
    document_manifest_service: DocumentManifestService = Depends(
        get_document_manifest_service
    ),
):
    """org_id is always the caller's own (actor.org_id), never
    client-suppliable; an org-less token is rejected outright (403)."""
    logger.info(
        "Search DocumentManifest resources",
        extra={"event": "route.search_document_manifests"},
    )
    return await _search(request, get_query(request), actor, document_manifest_service)


@router.post(
    "/_search",
    operation_id="search_document_manifests_post",
    summary="Search DocumentManifest resources (FHIR R4 search via POST)",
    description=(
        "Same search as `GET /`, with the parameters sent as an "
        "`application/x-www-form-urlencoded` body (R4 `POST [base]/[type]/_search`) — use it when "
        "the query string would be too long, or to keep search values out of URLs. Query-string "
        "parameters, if any, are combined with the body. " + _SEARCH_DESCRIPTION
    ),
    responses={**_LIST_200, **_ERR_SEARCH},
    openapi_extra={"parameters": _SEARCH_PARAMETERS, "requestBody": _FORM_BODY},
)
async def search_document_manifests_post(
    request: Request,
    actor: AuthUser = Depends(require_permission("document_manifest", "read")),
    document_manifest_service: DocumentManifestService = Depends(
        get_document_manifest_service
    ),
):
    logger.info(
        "Search DocumentManifest resources (POST _search)",
        extra={"event": "route.search_document_manifests_post"},
    )
    return await _search(
        request, await post_query(request), actor, document_manifest_service
    )


# ── Get ──────────────────────────────────────────────────────────────────


@router.get(
    "/{document_manifest_id}",
    operation_id="get_document_manifest_by_id",
    summary="Retrieve a DocumentManifest resource by public document_manifest_id",
    description=(
        "Scoped to the caller's own org — get_document_manifest_scoped() raises "
        "PermissionDeniedError (403) outright for an org-less token, or NotFoundError "
        "(404, never 403) if it belongs to a different org, so existence isn't leaked."
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND},
)
async def get_document_manifest(
    request: Request,
    document_manifest_id: int = Path(
        ..., ge=1, description="Public document_manifest identifier."
    ),
    actor: AuthUser = Depends(require_permission("document_manifest", "read")),
    document_manifest_service: DocumentManifestService = Depends(
        get_document_manifest_service
    ),
):
    logger.info(
        "Retrieve a DocumentManifest resource by public document_manifest_id",
        extra={
            "event": "route.get_document_manifest_by_id",
            "document_manifest_id": document_manifest_id,
        },
    )
    document_manifest = await document_manifest_service.get_document_manifest_scoped(
        document_manifest_id, actor.org_id
    )
    return fhir_response(document_manifest_service._to_fhir(document_manifest))


# ── Patch ────────────────────────────────────────────────────────────────


@router.patch(
    "/{document_manifest_id}",
    operation_id="patch_document_manifest",
    summary="Update a DocumentManifest resource",
    description=(
        "The request body is a partial FHIR R4 DocumentManifest (merge-patch on "
        "top-level elements). Only supplied elements are written; omitted elements are "
        "left unchanged. A supplied list (author, recipient, content, related) atomically "
        "replaces the stored entries, and `null` clears an element. Scoped to the "
        "caller's own org - patch_document_manifest() raises NotFoundError (404, not 403 "
        "- avoids leaking that a document manifest with this id exists in another org) if "
        "actor.org_id doesn't match. " + _CONTENT_NEG
    ),
    responses={**_SINGLE_200, **_ERR_NOT_FOUND, **_ERR_VALIDATION},
)
async def patch_document_manifest(
    payload: DocumentManifestPatchSchema,
    request: Request,
    document_manifest_id: int = Path(
        ..., ge=1, description="Public document_manifest identifier."
    ),
    actor: AuthUser = Depends(require_permission("document_manifest", "update")),
    document_manifest_service: DocumentManifestService = Depends(
        get_document_manifest_service
    ),
):
    """updated_by comes from the verified JWT (actor.sub); patch_document_manifest()
    raises NotFoundError (404, not 403) if actor.org_id doesn't match."""
    logger.info(
        "Update a DocumentManifest resource",
        extra={
            "event": "route.patch_document_manifest",
            "document_manifest_id": document_manifest_id,
        },
    )
    log_payload(logger, "document_manifest.patch.payload", payload)
    updated = await document_manifest_service.patch_document_manifest(
        document_manifest_id,
        payload,
        actor.sub,
        org_id=actor.org_id,
        body=await request.json(),
    )
    return fhir_response(document_manifest_service._to_fhir(updated))


# ── Delete ───────────────────────────────────────────────────────────────


@router.delete(
    "/{document_manifest_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="delete_document_manifest",
    summary="Delete a DocumentManifest resource",
    description=(
        "Permanently deletes the DocumentManifest and its search-index rows. "
        "Scoped to the caller's own org — raises NotFoundError (404, not 403) if the "
        "document_manifest exists but belongs to a different org. Returns 204 on success."
    ),
    responses={**_ERR_NOT_FOUND},
)
async def delete_document_manifest(
    document_manifest_id: int = Path(
        ..., ge=1, description="Public document_manifest identifier."
    ),
    actor: AuthUser = Depends(require_permission("document_manifest", "delete")),
    document_manifest_service: DocumentManifestService = Depends(
        get_document_manifest_service
    ),
):
    """delete_document_manifest() raises NotFoundError (404) if the id doesn't
    exist at all, or if it exists but belongs to a different org."""
    logger.info(
        "Delete a DocumentManifest resource",
        extra={
            "event": "route.delete_document_manifest",
            "document_manifest_id": document_manifest_id,
        },
    )
    await document_manifest_service.delete_document_manifest(
        document_manifest_id, org_id=actor.org_id
    )
