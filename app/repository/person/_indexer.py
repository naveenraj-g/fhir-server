"""
FHIR Person document -> search index. The only write-side mapper.

Person's whole resource is stored verbatim in PersonModel.content;
this module derives every *other* column and child row from it — exactly the
values the FHIR R4 Person search parameters filter on
(https://www.hl7.org/fhir/R4/person.html#search), nothing more. See
PersonModel's docstring for the parameter -> storage table; the shared
builders are in app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also
stored), so create and patch share one path: both hand over the full
post-write document.
"""

from __future__ import annotations

from app.core.phonetic import phonetic_key
from app.fhir.search import normalize
from app.models.person import (
    LINK_TYPES,
    ORGANIZATION_TYPES,
    PersonAddress,
    PersonIdentifier,
    PersonLink,
    PersonName,
    PersonTelecom,
)
from app.repository._content_index import (
    identifier_rows,
    norms,
    period_bounds,
    strings,
)
from app.schemas.enums import AddressUse, AdministrativeGender

from ._shared import typed


def index_columns(document: dict) -> dict:
    """Search columns on the person row itself."""
    gender = document.get("gender")
    try:
        gender = AdministrativeGender(gender) if gender else None
    except ValueError:
        gender = None  # the validator rejects a bad code before we get here
    birth = document.get("birthDate")
    birth_start, birth_end = period_bounds({"start": birth, "end": birth})
    organization = document.get("managingOrganization") or {}
    reference = organization.get("reference")
    identifier = organization.get("identifier") or {}
    parsed = typed(reference, ORGANIZATION_TYPES)
    return {
        "gender": gender,
        "birth_date_start": birth_start,
        "birth_date_end": birth_end,
        "organization_reference": reference,
        "organization_type": parsed[0] if parsed else None,
        "organization_id": parsed[1] if parsed else None,
        "organization_identifier_system": identifier.get("system"),
        "organization_identifier_value": identifier.get("value"),
    }


def _name_row(n: dict) -> PersonName:
    given, prefix, suffix = (
        strings(n.get("given")),
        strings(n.get("prefix")),
        strings(n.get("suffix")),
    )
    phonetic_source = " ".join([n.get("family") or "", *(given or [])]).strip()
    return PersonName(
        text=n.get("text"),
        text_norm=normalize(n.get("text")),
        family=n.get("family"),
        family_norm=normalize(n.get("family")),
        given=given,
        given_norm=norms(given),
        prefix=prefix,
        prefix_norm=norms(prefix),
        suffix=suffix,
        suffix_norm=norms(suffix),
        phonetic=phonetic_key(phonetic_source),
    )


def _telecom_row(t: dict) -> PersonTelecom | None:
    if not t.get("value"):
        return None
    return PersonTelecom(system=t.get("system"), value=t["value"], use=t.get("use"))


def _address_row(a: dict) -> PersonAddress:
    lines = strings(a.get("line"))
    return PersonAddress(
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


def _link_rows(document: dict) -> list:
    rows = []
    for link in document.get("link") or []:
        target = link.get("target") or {}
        reference = target.get("reference")
        identifier = target.get("identifier") or {}
        if not (reference or identifier.get("value")):
            continue
        parsed = typed(reference, LINK_TYPES)
        rows.append(
            PersonLink(
                reference_reference=reference,
                reference_type=parsed[0] if parsed else None,
                reference_id=parsed[1] if parsed else None,
                reference_identifier_system=identifier.get("system"),
                reference_identifier_value=identifier.get("value"),
            )
        )
    return rows


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by PersonModel relationship name."""
    return {
        "identifiers": [
            r
            for i in document.get("identifier") or []
            for r in identifier_rows(PersonIdentifier, i)
        ],
        "names": [_name_row(n) for n in document.get("name") or []],
        "telecoms": [
            r for t in document.get("telecom") or [] if (r := _telecom_row(t))
        ],
        "addresses": [_address_row(a) for a in document.get("address") or []],
        "links": _link_rows(document),
    }
