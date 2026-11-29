from app.core.config import settings
from app.core.logging import get_logger
from app.errors.auth import PermissionDeniedError
from app.errors.domain import NotFoundError
from app.errors.validation import FhirValidationError
from app.fhir.datatypes import merge_patch_fragment
from app.fhir.input_payload import fhir_create_document, fhir_patch_fragment
from app.fhir.mappers.coverage_eligibility_request import (
    to_fhir_coverage_eligibility_request,
)
from app.fhir.search import SearchContext, SearchRequest, parse_search
from app.fhir.validation import validate_resource
from app.models.coverage_eligibility_request import CoverageEligibilityRequestModel
from app.repository.coverage_eligibility_request import (
    CoverageEligibilityRequestRepository,
)
from app.repository.coverage_eligibility_request.search import (
    coverage_eligibility_request_search,
)
from app.schemas.coverage_eligibility_request import (
    CoverageEligibilityRequestCreateSchema,
    CoverageEligibilityRequestPatchSchema,
)

logger = get_logger(__name__)


class _CoreMixin:
    """All CoverageEligibilityRequest business logic. Like Organization, create/patch take
    a FHIR R4 CoverageEligibilityRequest as the request body and store it whole — see
    CoverageEligibilityRequestCreateSchema's docstring. Auth is identical: org_id comes
    from the verified JWT's activeOrganizationId claim (actor.org_id), never
    a client-suppliable field, and there's no org-less/super-admin bypass."""

    def __init__(self, repository: CoverageEligibilityRequestRepository):
        self.repository = repository

    # ── Formatters ────────────────────────────────────────────────────────

    def _to_fhir(
        self, coverage_eligibility_request: CoverageEligibilityRequestModel
    ) -> dict:
        return to_fhir_coverage_eligibility_request(coverage_eligibility_request)

    # ── Read ──────────────────────────────────────────────────────────────

    async def get_coverage_eligibility_request_scoped(
        self, coverage_eligibility_request_id: int, org_id: str | None
    ) -> CoverageEligibilityRequestModel:
        """Requires an org-scoped actor — raises PermissionDeniedError (403)
        for an org-less token instead of silently falling back to an
        unscoped lookup, then NotFoundError (404, never 403) if it belongs
        to a different org, so existence isn't leaked."""
        if not org_id:
            raise PermissionDeniedError(
                "CoverageEligibilityRequest operation requires an org-scoped token"
            )
        coverage_eligibility_request = (
            await self.repository.get_by_coverage_eligibility_request_id_in_org(
                coverage_eligibility_request_id, org_id
            )
        )
        if not coverage_eligibility_request:
            raise NotFoundError("CoverageEligibilityRequest not found")
        return coverage_eligibility_request

    async def search_coverage_eligibility_requests(
        self,
        query: list[tuple[str, str]],
        org_id: str | None,
        *,
        strict: bool = False,
        fhir_base: str | None = None,
    ) -> tuple[
        SearchRequest,
        list[CoverageEligibilityRequestModel],
        int | None,
        list[CoverageEligibilityRequestModel],
    ]:
        """FHIR R4 search. `query` is the raw (key, value) parameter list
        — parsed and validated here against the CoverageEligibilityRequest search
        registry (SearchError -> 400 OperationOutcome). `strict` is
        `Prefer: handling=strict`. Raises PermissionDeniedError (403) for an
        org-less token — same invariant as get_coverage_eligibility_request_scoped().

        Returns (parsed request, matches, total, included (type, row))."""
        if not org_id:
            raise PermissionDeniedError(
                "CoverageEligibilityRequest operation requires an org-scoped token"
            )
        request = parse_search(
            query,
            coverage_eligibility_request_search(),
            strict=strict,
            default_count=settings.pagination.default_limit,
            max_count=settings.pagination.max_limit,
        )
        ctx = SearchContext(tenant_id=org_id, fhir_base=fhir_base)
        rows, total, included = await self.repository.search(request, ctx)
        return request, rows, total, included

    # ── Write ─────────────────────────────────────────────────────────────

    async def create_coverage_eligibility_request(
        self,
        payload: CoverageEligibilityRequestCreateSchema,
        org_id: str | None,
        created_by: str | None,
        body: dict | None = None,
    ) -> CoverageEligibilityRequestModel:
        """org_id comes from the verified JWT's actor.org_id, not a client-
        supplied field — there is no bypass, so an org-less/platform token
        cannot create a CoverageEligibilityRequest at all.

        `body` is the raw request JSON, which is what base R4 validation
        checks (see app.fhir.input_payload); falls back to the parsed
        payload for internal callers that have no raw body."""
        if not org_id:
            raise PermissionDeniedError(
                "CoverageEligibilityRequest creation requires an org-scoped token"
            )
        # The body is already a FHIR CoverageEligibilityRequest — validate it as sent,
        # then store exactly that document.
        document = fhir_create_document(
            self._raw(payload, body), "CoverageEligibilityRequest"
        )
        await self._validate_base_r4(document, org_id)
        coverage_eligibility_request = await self.repository.create_full(
            document, org_id, created_by
        )
        logger.info(
            "CoverageEligibilityRequest created",
            extra={
                "event": "coverage_eligibility_request.created",
                "coverage_eligibility_request_id": coverage_eligibility_request.coverage_eligibility_request_id,
            },
        )
        return coverage_eligibility_request

    async def patch_coverage_eligibility_request(
        self,
        coverage_eligibility_request_id: int,
        payload: CoverageEligibilityRequestPatchSchema,
        updated_by: str | None = None,
        org_id: str | None = None,
        body: dict | None = None,
    ) -> CoverageEligibilityRequestModel:
        """org_id comes from the verified JWT's actor.org_id — no bypass: a
        missing org_id or a coverage_eligibility_request belonging to a different org both
        raise NotFoundError (404), never 403, so existence isn't leaked.

        The current row is fetched (rather than a lightweight existence
        check) because base R4 validation needs it: a PATCH payload is
        partial by nature, so it's merged onto the resource's current full
        FHIR representation before validating — see
        app.fhir.input_payload.fhir_patch_fragment()."""
        if not org_id:
            self._log_org_scope_miss("patch", coverage_eligibility_request_id, org_id)
            raise NotFoundError("CoverageEligibilityRequest not found")
        existing = await self.repository.get_by_coverage_eligibility_request_id_in_org(
            coverage_eligibility_request_id, org_id
        )
        if not existing:
            self._log_org_scope_miss("patch", coverage_eligibility_request_id, org_id)
            raise NotFoundError("CoverageEligibilityRequest not found")

        fragment, touched = fhir_patch_fragment(self._raw(payload, body))
        merged = merge_patch_fragment(
            to_fhir_coverage_eligibility_request(existing), fragment, touched
        )
        await self._validate_base_r4(merged, org_id)

        # `merged` — the resource as it will look after this patch — is what
        # was just validated, and exactly what gets stored.
        updated = await self.repository.patch_full(
            coverage_eligibility_request_id, merged, updated_by
        )
        if not updated:
            raise NotFoundError("CoverageEligibilityRequest not found")
        logger.info(
            "CoverageEligibilityRequest updated",
            extra={
                "event": "coverage_eligibility_request.updated",
                "coverage_eligibility_request_id": coverage_eligibility_request_id,
                "fields": sorted(touched),
            },
        )
        return updated

    async def delete_coverage_eligibility_request(
        self, coverage_eligibility_request_id: int, org_id: str | None = None
    ) -> None:
        """Same org_id ownership gate as patch_coverage_eligibility_request."""
        if (
            not org_id
            or not await self.repository.coverage_eligibility_request_belongs_to_org(
                coverage_eligibility_request_id, org_id
            )
        ):
            self._log_org_scope_miss("delete", coverage_eligibility_request_id, org_id)
            raise NotFoundError("CoverageEligibilityRequest not found")
        deleted = await self.repository.delete(coverage_eligibility_request_id)
        if not deleted:
            raise NotFoundError("CoverageEligibilityRequest not found")
        logger.info(
            "CoverageEligibilityRequest deleted",
            extra={
                "event": "coverage_eligibility_request.deleted",
                "coverage_eligibility_request_id": coverage_eligibility_request_id,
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
        errors = await validate_resource(
            "CoverageEligibilityRequest", fhir_resource, org_id=org_id
        )
        if errors:
            logger.warning(
                "CoverageEligibilityRequest failed base R4 validation",
                extra={
                    "event": "coverage_eligibility_request.base_r4_invalid",
                    "errors": errors,
                },
            )
            raise FhirValidationError(errors)

    # ── Logging helpers ───────────────────────────────────────────────────

    @staticmethod
    def _log_org_scope_miss(
        operation: str, coverage_eligibility_request_id: int, org_id: str | None
    ) -> None:
        """The tenant gate rejected a write. The caller gets a plain 404 —
        deliberately indistinguishable from "no such coverage_eligibility_request" — so this
        log line is the only place the distinction is recorded. Worth WARNING
        because a repeated cross-org miss is a very different signal from a
        typo'd id."""
        logger.warning(
            "CoverageEligibilityRequest write rejected by org scope",
            extra={
                "event": "coverage_eligibility_request.org_scope_miss",
                "operation": operation,
                "coverage_eligibility_request_id": coverage_eligibility_request_id,
                "reason": "no_org_token" if not org_id else "different_org",
            },
        )
