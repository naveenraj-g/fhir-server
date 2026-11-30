"""
FHIR InsurancePlan document -> search index. The only write-side mapper.

InsurancePlan's whole resource is stored verbatim in InsurancePlanModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4
InsurancePlan search parameters filter on (https://www.hl7.org/fhir/R4/insuranceplan.html#search),
nothing more. See InsurancePlanModel's docstring for the parameter -> storage table; the shared
builders are in app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from app.core.phonetic import phonetic_key
from app.fhir.search import normalize
from app.models.insurance_plan import (
    ORGANIZATION_TYPES,
    InsurancePlanAddress,
    InsurancePlanEndpoint,
    InsurancePlanIdentifier,
    InsurancePlanStatus,
    InsurancePlanType,
)
from app.repository._content_index import (
    endpoint_row,
    identifier_rows,
    norms,
    strings,
    type_rows,
)
from app.schemas.enums import AddressUse

from ._shared import typed


def _status(code: str | None) -> InsurancePlanStatus | None:
    """The enum member for a status code; None for a missing or unknown one."""
    return next((m for m in InsurancePlanStatus if m.value == code), None)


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
    """Search columns on the insurance plan row itself."""
    aliases = strings(document.get("alias"))
    return {
        "status": _status(document.get("status")),
        "name": document.get("name"),
        "name_norm": normalize(document.get("name")),
        "alias": aliases,
        "alias_norm": norms(aliases),
        "name_phonetic": phonetic_key(document.get("name")),
        **_ref_columns("owned_by", document.get("ownedBy"), ORGANIZATION_TYPES),
        **_ref_columns(
            "administered_by", document.get("administeredBy"), ORGANIZATION_TYPES
        ),
    }


def _address_row(a: dict) -> InsurancePlanAddress:
    lines = strings(a.get("line"))
    return InsurancePlanAddress(
        use=AddressUse(a["use"]) if a.get("use") else None,
        text=a.get("text"),
        text_norm=normalize(a.get("text")),
        line=lines,
        line_norm=norms(lines),
        city=a.get("city"),
        city_norm=normalize(a.get("city")),
        district=a.get("district"),
        district_norm=normalize(a.get("district")),
        state=a.get("state"),
        state_norm=normalize(a.get("state")),
        postal_code=a.get("postalCode"),
        postal_code_norm=normalize(a.get("postalCode")),
        country=a.get("country"),
        country_norm=normalize(a.get("country")),
    )


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by InsurancePlanModel relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(InsurancePlanIdentifier, identifier)
        ],
        "types": [
            row
            for concept in document.get("type") or []
            for row in type_rows(InsurancePlanType, concept)
        ],
        "addresses": [
            _address_row(contact["address"])
            for contact in document.get("contact") or []
            if contact.get("address")
        ],
        "endpoints": [
            row
            for endpoint in document.get("endpoint") or []
            if (row := endpoint_row(InsurancePlanEndpoint, endpoint))
        ],
    }
