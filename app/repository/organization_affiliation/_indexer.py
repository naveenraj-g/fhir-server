"""
FHIR OrganizationAffiliation document -> search index. The only write-side mapper.

OrganizationAffiliation's whole resource is stored verbatim in
OrganizationAffiliationModel.content; this module derives every *other* column and child row
from it - exactly the values the FHIR R4 OrganizationAffiliation search parameters filter on
(https://www.hl7.org/fhir/R4/organizationaffiliation.html#search), nothing more. See
OrganizationAffiliationModel's docstring for the parameter -> storage table; the shared builders
are in app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.models.organization_affiliation import (
    ORGANIZATION_TYPES,
    REFERENCE_PARAMS,
    TOKEN_PARAMS,
    OrganizationAffiliationIdentifier,
    OrganizationAffiliationReference,
    OrganizationAffiliationTelecom,
    OrganizationAffiliationToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import typed


def _ref_columns(prefix: str, ref: dict | None, allowed: tuple[str, ...]) -> dict:
    ref = ref or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    parsed = typed(reference, allowed)
    return {
        f"{prefix}_reference": reference,
        f"{prefix}_type": parsed[0] if parsed else None,
        f"{prefix}_id": parsed[1] if parsed else None,
        f"{prefix}_identifier_system": identifier.get("system"),
        f"{prefix}_identifier_value": identifier.get("value"),
    }


def index_columns(document: dict) -> dict:
    """Search columns on the organization affiliation row itself."""
    period = document.get("period")
    start, end = period_bounds(period) if period else (None, None)
    return {
        "active": document.get("active"),
        "period_start": start,
        "period_end": end,
        **_ref_columns(
            "organization", document.get("organization"), ORGANIZATION_TYPES
        ),
        **_ref_columns(
            "participating_organization",
            document.get("participatingOrganization"),
            ORGANIZATION_TYPES,
        ),
    }


def _telecom_row(t: dict) -> OrganizationAffiliationTelecom | None:
    if not t.get("value"):
        return None
    return OrganizationAffiliationTelecom(
        system=t.get("system"), value=t["value"], use=t.get("use")
    )


def _reference_rows(param: str, resource_type: str, refs: list) -> list:
    rows = []
    for ref in refs:
        reference = ref.get("reference")
        identifier = ref.get("identifier") or {}
        if not (reference or identifier.get("value")):
            continue
        parsed = typed(reference, (resource_type,))
        rows.append(
            OrganizationAffiliationReference(
                param=param,
                reference_reference=reference,
                reference_type=parsed[0] if parsed else None,
                reference_id=parsed[1] if parsed else None,
                reference_identifier_system=identifier.get("system"),
                reference_identifier_value=identifier.get("value"),
            )
        )
    return rows


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by OrganizationAffiliationModel relationship name."""
    tokens = []
    for param, element in TOKEN_PARAMS.items():
        model = partial(OrganizationAffiliationToken, param=param)
        for concept in document.get(element) or []:
            tokens.extend(type_rows(model, concept))
    references = []
    for param, (element, resource_type) in REFERENCE_PARAMS.items():
        references.extend(
            _reference_rows(param, resource_type, document.get(element) or [])
        )
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(OrganizationAffiliationIdentifier, identifier)
        ],
        "telecoms": [
            row for t in document.get("telecom") or [] if (row := _telecom_row(t))
        ],
        "tokens": tokens,
        "references": references,
    }
