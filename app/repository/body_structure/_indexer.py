"""
FHIR BodyStructure document -> search index. The only write-side mapper.

BodyStructure's whole resource is stored verbatim in BodyStructureModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4 BodyStructure
search parameters filter on (https://www.hl7.org/fhir/R4/bodystructure.html#search), nothing
more. See BodyStructureModel's docstring for the parameter -> storage table; the shared builders
are in app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.models.body_structure import (
    PATIENT_TYPES,
    BodyStructureIdentifier,
    BodyStructureToken,
)
from app.repository._content_index import identifier_rows, type_rows

from ._shared import typed

# search parameter (and element) held in the token table; each is a 0..1 CodeableConcept
_TOKEN_ELEMENTS = ("location", "morphology")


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
    """Search columns on the body structure row itself."""
    return _ref_columns("patient", document.get("patient"), PATIENT_TYPES)


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by BodyStructureModel relationship name."""
    return {
        "identifiers": [
            row
            for identifier in document.get("identifier") or []
            for row in identifier_rows(BodyStructureIdentifier, identifier)
        ],
        "tokens": [
            row
            for element in _TOKEN_ELEMENTS
            if document.get(element)
            for row in type_rows(
                partial(BodyStructureToken, param=element), document[element]
            )
        ],
    }
