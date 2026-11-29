from app.core.config import settings
from app.core.logging import get_logger
from app.errors.auth import PermissionDeniedError
from app.errors.domain import NotFoundError
from app.errors.validation import FhirValidationError
from app.fhir.input_payload import fhir_create_document
from app.fhir.mappers.audit_event import to_fhir_audit_event
from app.fhir.search import SearchContext, SearchRequest, parse_search
from app.fhir.validation import validate_resource
from app.models.audit_event import AuditEventModel
from app.repository.audit_event import AuditEventRepository
from app.repository.audit_event.search import audit_event_search
from app.schemas.audit_event import (
    AuditEventCreateSchema,
)

logger = get_logger(__name__)


class _CoreMixin:
    """All AuditEvent business logic (append-only: no patch, no delete). Create takes a FHIR R4
    AuditEvent as the request body and stores it whole - see
    AuditEventCreateSchema's docstring. org_id comes from the verified JWT's activeOrganizationId
    claim (actor.org_id), never a client-suppliable field, and there's no org-less/super-admin
    bypass."""

    def __init__(self, repository: AuditEventRepository):
        self.repository = repository

    # ── Formatters ────────────────────────────────────────────────────────

    def _to_fhir(self, audit_event: AuditEventModel) -> dict:
        return to_fhir_audit_event(audit_event)

    # ── Read ──────────────────────────────────────────────────────────────

    async def get_audit_event_scoped(
        self, audit_event_id: int, org_id: str | None
    ) -> AuditEventModel:
        """Requires an org-scoped actor — raises PermissionDeniedError (403)
        for an org-less token instead of silently falling back to an
        unscoped lookup, then NotFoundError (404, never 403) if it belongs
        to a different org, so existence isn't leaked."""
        if not org_id:
            raise PermissionDeniedError(
                "AuditEvent operation requires an org-scoped token"
            )
        audit_event = await self.repository.get_by_audit_event_id_in_org(
            audit_event_id, org_id
        )
        if not audit_event:
            raise NotFoundError("AuditEvent not found")
        return audit_event

    async def search_audit_events(
        self,
        query: list[tuple[str, str]],
        org_id: str | None,
        *,
        strict: bool = False,
        fhir_base: str | None = None,
    ) -> tuple[SearchRequest, list[AuditEventModel], int | None, list[AuditEventModel]]:
        """FHIR R4 search. `query` is the raw (key, value) parameter list
        — parsed and validated here against the AuditEvent search
        registry (SearchError -> 400 OperationOutcome). `strict` is
        `Prefer: handling=strict`. Raises PermissionDeniedError (403) for an
        org-less token — same invariant as get_audit_event_scoped().

        Returns (parsed request, matches, total, included (type, row))."""
        if not org_id:
            raise PermissionDeniedError(
                "AuditEvent operation requires an org-scoped token"
            )
        request = parse_search(
            query,
            audit_event_search(),
            strict=strict,
            default_count=settings.pagination.default_limit,
            max_count=settings.pagination.max_limit,
        )
        ctx = SearchContext(tenant_id=org_id, fhir_base=fhir_base)
        rows, total, included = await self.repository.search(request, ctx)
        return request, rows, total, included

    # ── Write ─────────────────────────────────────────────────────────────

    async def create_audit_event(
        self,
        payload: AuditEventCreateSchema,
        org_id: str | None,
        created_by: str | None,
        body: dict | None = None,
    ) -> AuditEventModel:
        """org_id comes from the verified JWT's actor.org_id, not a client-
        supplied field — there is no bypass, so an org-less/platform token
        cannot create an AuditEvent at all.

        `body` is the raw request JSON, which is what base R4 validation
        checks (see app.fhir.input_payload); falls back to the parsed
        payload for internal callers that have no raw body."""
        if not org_id:
            raise PermissionDeniedError(
                "AuditEvent creation requires an org-scoped token"
            )
        # The body is already a FHIR AuditEvent — validate it as sent,
        # then store exactly that document.
        document = fhir_create_document(self._raw(payload, body), "AuditEvent")
        await self._validate_base_r4(document, org_id)
        audit_event = await self.repository.create_full(document, org_id, created_by)
        logger.info(
            "AuditEvent created",
            extra={
                "event": "audit_event.created",
                "audit_event_id": audit_event.audit_event_id,
            },
        )
        return audit_event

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
        errors = await validate_resource("AuditEvent", fhir_resource, org_id=org_id)
        if errors:
            logger.warning(
                "AuditEvent failed base R4 validation",
                extra={"event": "audit_event.base_r4_invalid", "errors": errors},
            )
            raise FhirValidationError(errors)
