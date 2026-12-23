import re

from app.core.config import settings
from app.core.logging import get_logger
from app.errors.auth import PermissionDeniedError
from app.errors.domain import NotFoundError
from app.errors.fhir_codes import IssueType
from app.errors.validation import FhirValidationError
from app.fhir.datatypes import merge_patch_fragment
from app.fhir.input_payload import fhir_create_document, fhir_patch_fragment
from app.fhir.mappers.charge_item_definition import to_fhir_charge_item_definition
from app.fhir.search import SearchContext, SearchRequest, parse_search
from app.fhir.validation import validate_resource
from app.models.charge_item_definition import INSTANCE_TYPES, ChargeItemDefinitionModel
from app.repository.charge_item_definition import ChargeItemDefinitionRepository
from app.repository.charge_item_definition.search import charge_item_definition_search
from app.schemas.charge_item_definition import (
    ChargeItemDefinitionCreateSchema,
    ChargeItemDefinitionPatchSchema,
)

logger = get_logger(__name__)

# A relative reference: `Type/<id>`, optionally versioned.
_RELATIVE = re.compile(
    r"^(?P<type>[A-Za-z]+)/[A-Za-z0-9\-.]{1,64}(?:/_history/[A-Za-z0-9\-.]{1,64})?$"
)


def instance_target_errors(document: dict) -> list[dict]:
    """`instance` is a Reference to one of seven resource types (R5). Neither validator reliably
    rejects another type (the HL7 validator cannot see what a relative reference points at, and
    the native check only reads that `reference` is a string), so a relative `Type/<id>`, and the
    `type` element a Reference may carry, are checked here against INSTANCE_TYPES. An absolute
    URL or a logical reference with no `type` names no type to check."""
    errors = []
    for index, ref in enumerate(document.get("instance") or []):
        match = _RELATIVE.match(ref.get("reference") or "")
        named = {match["type"] if match else None, ref.get("type")} - {None}
        for resource_type in sorted(named - set(INSTANCE_TYPES)):
            field = f"instance[{index}]"
            errors.append(
                {
                    "field": field,
                    "message": (
                        f"{field}: {resource_type} is not a valid target; instance is a "
                        f"reference to one of {', '.join(INSTANCE_TYPES)}"
                    ),
                    "issue_type": IssueType.VALUE,
                }
            )
    return errors


class _CoreMixin:
    """All ChargeItemDefinition business logic. Like Organization, create/patch take
    a FHIR R5 ChargeItemDefinition (the one resource served in R5) as the request body and
    store it whole — see
    ChargeItemDefinitionCreateSchema's docstring. Auth is identical: org_id comes
    from the verified JWT's activeOrganizationId claim (actor.org_id), never
    a client-suppliable field, and there's no org-less/super-admin bypass."""

    def __init__(self, repository: ChargeItemDefinitionRepository):
        self.repository = repository

    # ── Formatters ────────────────────────────────────────────────────────

    def _to_fhir(self, charge_item_definition: ChargeItemDefinitionModel) -> dict:
        return to_fhir_charge_item_definition(charge_item_definition)

    # ── Read ──────────────────────────────────────────────────────────────

    async def get_charge_item_definition_scoped(
        self, charge_item_definition_id: int, org_id: str | None
    ) -> ChargeItemDefinitionModel:
        """Requires an org-scoped actor — raises PermissionDeniedError (403)
        for an org-less token instead of silently falling back to an
        unscoped lookup, then NotFoundError (404, never 403) if it belongs
        to a different org, so existence isn't leaked."""
        if not org_id:
            raise PermissionDeniedError(
                "ChargeItemDefinition operation requires an org-scoped token"
            )
        charge_item_definition = (
            await self.repository.get_by_charge_item_definition_id_in_org(
                charge_item_definition_id, org_id
            )
        )
        if not charge_item_definition:
            raise NotFoundError("ChargeItemDefinition not found")
        return charge_item_definition

    async def search_charge_item_definitions(
        self,
        query: list[tuple[str, str]],
        org_id: str | None,
        *,
        strict: bool = False,
        fhir_base: str | None = None,
    ) -> tuple[
        SearchRequest,
        list[ChargeItemDefinitionModel],
        int | None,
        list[ChargeItemDefinitionModel],
    ]:
        """FHIR search. `query` is the raw (key, value) parameter list
        — parsed and validated here against the ChargeItemDefinition search
        registry (SearchError -> 400 OperationOutcome). `strict` is
        `Prefer: handling=strict`. Raises PermissionDeniedError (403) for an
        org-less token — same invariant as get_charge_item_definition_scoped().

        Returns (parsed request, matches, total, included (type, row))."""
        if not org_id:
            raise PermissionDeniedError(
                "ChargeItemDefinition operation requires an org-scoped token"
            )
        request = parse_search(
            query,
            charge_item_definition_search(),
            strict=strict,
            default_count=settings.pagination.default_limit,
            max_count=settings.pagination.max_limit,
        )
        ctx = SearchContext(tenant_id=org_id, fhir_base=fhir_base)
        rows, total, included = await self.repository.search(request, ctx)
        return request, rows, total, included

    # ── Write ─────────────────────────────────────────────────────────────

    async def create_charge_item_definition(
        self,
        payload: ChargeItemDefinitionCreateSchema,
        org_id: str | None,
        created_by: str | None,
        body: dict | None = None,
    ) -> ChargeItemDefinitionModel:
        """org_id comes from the verified JWT's actor.org_id, not a client-
        supplied field — there is no bypass, so an org-less/platform token
        cannot create a ChargeItemDefinition at all.

        `body` is the raw request JSON, which is what base R5 validation
        checks (see app.fhir.input_payload); falls back to the parsed
        payload for internal callers that have no raw body."""
        if not org_id:
            raise PermissionDeniedError(
                "ChargeItemDefinition creation requires an org-scoped token"
            )
        # The body is already a FHIR ChargeItemDefinition — validate it as sent,
        # then store exactly that document.
        document = fhir_create_document(
            self._raw(payload, body), "ChargeItemDefinition"
        )
        await self._validate_base_r4(document, org_id)
        charge_item_definition = await self.repository.create_full(
            document, org_id, created_by
        )
        logger.info(
            "ChargeItemDefinition created",
            extra={
                "event": "charge_item_definition.created",
                "charge_item_definition_id": charge_item_definition.charge_item_definition_id,
            },
        )
        return charge_item_definition

    async def patch_charge_item_definition(
        self,
        charge_item_definition_id: int,
        payload: ChargeItemDefinitionPatchSchema,
        updated_by: str | None = None,
        org_id: str | None = None,
        body: dict | None = None,
    ) -> ChargeItemDefinitionModel:
        """org_id comes from the verified JWT's actor.org_id — no bypass: a
        missing org_id or a charge_item_definition belonging to a different org both
        raise NotFoundError (404), never 403, so existence isn't leaked.

        The current row is fetched (rather than a lightweight existence
        check) because base R5 validation needs it: a PATCH payload is
        partial by nature, so it's merged onto the resource's current full
        FHIR representation before validating — see
        app.fhir.input_payload.fhir_patch_fragment()."""
        if not org_id:
            self._log_org_scope_miss("patch", charge_item_definition_id, org_id)
            raise NotFoundError("ChargeItemDefinition not found")
        existing = await self.repository.get_by_charge_item_definition_id_in_org(
            charge_item_definition_id, org_id
        )
        if not existing:
            self._log_org_scope_miss("patch", charge_item_definition_id, org_id)
            raise NotFoundError("ChargeItemDefinition not found")

        fragment, touched = fhir_patch_fragment(self._raw(payload, body))
        merged = merge_patch_fragment(
            to_fhir_charge_item_definition(existing), fragment, touched
        )
        await self._validate_base_r4(merged, org_id)

        # `merged` — the resource as it will look after this patch — is what
        # was just validated, and exactly what gets stored.
        updated = await self.repository.patch_full(
            charge_item_definition_id, merged, updated_by
        )
        if not updated:
            raise NotFoundError("ChargeItemDefinition not found")
        logger.info(
            "ChargeItemDefinition updated",
            extra={
                "event": "charge_item_definition.updated",
                "charge_item_definition_id": charge_item_definition_id,
                "fields": sorted(touched),
            },
        )
        return updated

    async def delete_charge_item_definition(
        self, charge_item_definition_id: int, org_id: str | None = None
    ) -> None:
        """Same org_id ownership gate as patch_charge_item_definition."""
        if (
            not org_id
            or not await self.repository.charge_item_definition_belongs_to_org(
                charge_item_definition_id, org_id
            )
        ):
            self._log_org_scope_miss("delete", charge_item_definition_id, org_id)
            raise NotFoundError("ChargeItemDefinition not found")
        deleted = await self.repository.delete(charge_item_definition_id)
        if not deleted:
            raise NotFoundError("ChargeItemDefinition not found")
        logger.info(
            "ChargeItemDefinition deleted",
            extra={
                "event": "charge_item_definition.deleted",
                "charge_item_definition_id": charge_item_definition_id,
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
        validation against FHIR R5's base definition (this resource is served in R5, so the
        R4 country / organization profile chain does not apply - see app/fhir/versions.py).
        Delegates to validate_resource(), which picks the actual backend
        (this project's own structural-only check, or the HL7 Java validator
        sidecar) per settings.fhir_validation.backend — see
        OrganizationService._validate_base_r4 for the full note."""
        errors = await validate_resource(
            "ChargeItemDefinition", fhir_resource, org_id=org_id
        )
        errors = [*errors, *instance_target_errors(fhir_resource)]
        if errors:
            logger.warning(
                "ChargeItemDefinition failed base R5 validation",
                extra={
                    "event": "charge_item_definition.base_r4_invalid",
                    "errors": errors,
                },
            )
            raise FhirValidationError(errors)

    # ── Logging helpers ───────────────────────────────────────────────────

    @staticmethod
    def _log_org_scope_miss(
        operation: str, charge_item_definition_id: int, org_id: str | None
    ) -> None:
        """The tenant gate rejected a write. The caller gets a plain 404 —
        deliberately indistinguishable from "no such charge_item_definition" — so this
        log line is the only place the distinction is recorded. Worth WARNING
        because a repeated cross-org miss is a very different signal from a
        typo'd id."""
        logger.warning(
            "ChargeItemDefinition write rejected by org scope",
            extra={
                "event": "charge_item_definition.org_scope_miss",
                "operation": operation,
                "charge_item_definition_id": charge_item_definition_id,
                "reason": "no_org_token" if not org_id else "different_org",
            },
        )
