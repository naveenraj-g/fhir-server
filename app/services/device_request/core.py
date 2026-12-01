from app.core.config import settings
from app.core.logging import get_logger
from app.errors.auth import PermissionDeniedError
from app.errors.domain import NotFoundError
from app.errors.validation import FhirValidationError
from app.fhir.datatypes import merge_patch_fragment
from app.fhir.input_payload import fhir_create_document, fhir_patch_fragment
from app.fhir.mappers.device_request import to_fhir_device_request
from app.fhir.search import SearchContext, SearchRequest, parse_search
from app.fhir.validation import validate_resource
from app.models.device_request import DeviceRequestModel
from app.repository.device_request import DeviceRequestRepository
from app.repository.device_request.search import device_request_search
from app.schemas.device_request import (
    DeviceRequestCreateSchema,
    DeviceRequestPatchSchema,
)

logger = get_logger(__name__)


class _CoreMixin:
    """All DeviceRequest business logic. Like Organization, create/patch take
    a FHIR R4 DeviceRequest as the request body and store it whole — see
    DeviceRequestCreateSchema's docstring. Auth is identical: org_id comes
    from the verified JWT's activeOrganizationId claim (actor.org_id), never
    a client-suppliable field, and there's no org-less/super-admin bypass."""

    def __init__(self, repository: DeviceRequestRepository):
        self.repository = repository

    # ── Formatters ────────────────────────────────────────────────────────

    def _to_fhir(self, device_request: DeviceRequestModel) -> dict:
        return to_fhir_device_request(device_request)

    # ── Read ──────────────────────────────────────────────────────────────

    async def get_device_request_scoped(
        self, device_request_id: int, org_id: str | None
    ) -> DeviceRequestModel:
        """Requires an org-scoped actor — raises PermissionDeniedError (403)
        for an org-less token instead of silently falling back to an
        unscoped lookup, then NotFoundError (404, never 403) if it belongs
        to a different org, so existence isn't leaked."""
        if not org_id:
            raise PermissionDeniedError(
                "DeviceRequest operation requires an org-scoped token"
            )
        device_request = await self.repository.get_by_device_request_id_in_org(
            device_request_id, org_id
        )
        if not device_request:
            raise NotFoundError("DeviceRequest not found")
        return device_request

    async def search_device_requests(
        self,
        query: list[tuple[str, str]],
        org_id: str | None,
        *,
        strict: bool = False,
        fhir_base: str | None = None,
    ) -> tuple[
        SearchRequest, list[DeviceRequestModel], int | None, list[DeviceRequestModel]
    ]:
        """FHIR R4 search. `query` is the raw (key, value) parameter list
        — parsed and validated here against the DeviceRequest search
        registry (SearchError -> 400 OperationOutcome). `strict` is
        `Prefer: handling=strict`. Raises PermissionDeniedError (403) for an
        org-less token — same invariant as get_device_request_scoped().

        Returns (parsed request, matches, total, included (type, row))."""
        if not org_id:
            raise PermissionDeniedError(
                "DeviceRequest operation requires an org-scoped token"
            )
        request = parse_search(
            query,
            device_request_search(),
            strict=strict,
            default_count=settings.pagination.default_limit,
            max_count=settings.pagination.max_limit,
        )
        ctx = SearchContext(tenant_id=org_id, fhir_base=fhir_base)
        rows, total, included = await self.repository.search(request, ctx)
        return request, rows, total, included

    # ── Write ─────────────────────────────────────────────────────────────

    async def create_device_request(
        self,
        payload: DeviceRequestCreateSchema,
        org_id: str | None,
        created_by: str | None,
        body: dict | None = None,
    ) -> DeviceRequestModel:
        """org_id comes from the verified JWT's actor.org_id, not a client-
        supplied field — there is no bypass, so an org-less/platform token
        cannot create a DeviceRequest at all.

        `body` is the raw request JSON, which is what base R4 validation
        checks (see app.fhir.input_payload); falls back to the parsed
        payload for internal callers that have no raw body."""
        if not org_id:
            raise PermissionDeniedError(
                "DeviceRequest creation requires an org-scoped token"
            )
        # The body is already a FHIR DeviceRequest — validate it as sent,
        # then store exactly that document.
        document = fhir_create_document(self._raw(payload, body), "DeviceRequest")
        await self._validate_base_r4(document, org_id)
        device_request = await self.repository.create_full(document, org_id, created_by)
        logger.info(
            "DeviceRequest created",
            extra={
                "event": "device_request.created",
                "device_request_id": device_request.device_request_id,
            },
        )
        return device_request

    async def patch_device_request(
        self,
        device_request_id: int,
        payload: DeviceRequestPatchSchema,
        updated_by: str | None = None,
        org_id: str | None = None,
        body: dict | None = None,
    ) -> DeviceRequestModel:
        """org_id comes from the verified JWT's actor.org_id — no bypass: a
        missing org_id or a device_request belonging to a different org both
        raise NotFoundError (404), never 403, so existence isn't leaked.

        The current row is fetched (rather than a lightweight existence
        check) because base R4 validation needs it: a PATCH payload is
        partial by nature, so it's merged onto the resource's current full
        FHIR representation before validating — see
        app.fhir.input_payload.fhir_patch_fragment()."""
        if not org_id:
            self._log_org_scope_miss("patch", device_request_id, org_id)
            raise NotFoundError("DeviceRequest not found")
        existing = await self.repository.get_by_device_request_id_in_org(
            device_request_id, org_id
        )
        if not existing:
            self._log_org_scope_miss("patch", device_request_id, org_id)
            raise NotFoundError("DeviceRequest not found")

        fragment, touched = fhir_patch_fragment(self._raw(payload, body))
        merged = merge_patch_fragment(
            to_fhir_device_request(existing), fragment, touched
        )
        await self._validate_base_r4(merged, org_id)

        # `merged` — the resource as it will look after this patch — is what
        # was just validated, and exactly what gets stored.
        updated = await self.repository.patch_full(
            device_request_id, merged, updated_by
        )
        if not updated:
            raise NotFoundError("DeviceRequest not found")
        logger.info(
            "DeviceRequest updated",
            extra={
                "event": "device_request.updated",
                "device_request_id": device_request_id,
                "fields": sorted(touched),
            },
        )
        return updated

    async def delete_device_request(
        self, device_request_id: int, org_id: str | None = None
    ) -> None:
        """Same org_id ownership gate as patch_device_request."""
        if not org_id or not await self.repository.device_request_belongs_to_org(
            device_request_id, org_id
        ):
            self._log_org_scope_miss("delete", device_request_id, org_id)
            raise NotFoundError("DeviceRequest not found")
        deleted = await self.repository.delete(device_request_id)
        if not deleted:
            raise NotFoundError("DeviceRequest not found")
        logger.info(
            "DeviceRequest deleted",
            extra={
                "event": "device_request.deleted",
                "device_request_id": device_request_id,
            },
        )

    # ── Validation helpers ────────────────────────────────────────────────

    @staticmethod
    def _raw(payload, body: dict | None) -> dict:
        """The client's request JSON as sent; when there isn't one (an
        internal caller), the parsed payload's supplied fields instead."""
        if body is not None:
            return body
        return payload.model_dump(mode="json", exclude_unset=True, by_alias=True)

    @staticmethod
    async def _validate_base_r4(fhir_resource: dict, org_id: str | None = None) -> None:
        """Raises FhirValidationError (422) if `fhir_resource` fails
        validation against the most specific applicable layer of the
        base -> country -> organization profile chain (see
        docs/architecture/fhir-profiling-and-extensibility-strategy.md).
        Delegates to validate_resource(), which picks the actual backend
        (this project's own structural-only check, or the HL7 Java validator
        sidecar) per settings.fhir_validation.backend — see
        OrganizationService._validate_base_r4 for the full note."""
        errors = await validate_resource("DeviceRequest", fhir_resource, org_id=org_id)
        if errors:
            logger.warning(
                "DeviceRequest failed base R4 validation",
                extra={"event": "device_request.base_r4_invalid", "errors": errors},
            )
            raise FhirValidationError(errors)

    # ── Logging helpers ───────────────────────────────────────────────────

    @staticmethod
    def _log_org_scope_miss(
        operation: str, device_request_id: int, org_id: str | None
    ) -> None:
        """The tenant gate rejected a write. The caller gets a plain 404 —
        deliberately indistinguishable from "no such device_request" — so this
        log line is the only place the distinction is recorded. Worth WARNING
        because a repeated cross-org miss is a very different signal from a
        typo'd id."""
        logger.warning(
            "DeviceRequest write rejected by org scope",
            extra={
                "event": "device_request.org_scope_miss",
                "operation": operation,
                "device_request_id": device_request_id,
                "reason": "no_org_token" if not org_id else "different_org",
            },
        )
