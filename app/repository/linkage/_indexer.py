"""
FHIR Linkage document -> search index. The only write-side mapper.

Linkage's whole resource is stored verbatim in LinkageModel.content; this module derives every
*other* column and child row from it - exactly the values the FHIR R4 Linkage search parameters
filter on (https://www.hl7.org/fhir/R4/linkage.html#search), nothing more. See LinkageModel's
docstring for the parameter -> storage table.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from app.models.linkage import AUTHOR_TYPES, ITEM_TYPES, LinkageItem

from ._shared import typed


def index_columns(document: dict) -> dict:
    """Search columns on the linkage row itself."""
    ref = document.get("author") or {}
    reference = ref.get("reference")
    identifier = ref.get("identifier") or {}
    parsed = typed(reference, AUTHOR_TYPES)
    return {
        "author_reference": reference,
        "author_type": parsed[0] if parsed else None,
        "author_id": parsed[1] if parsed else None,
        "author_identifier_system": identifier.get("system"),
        "author_identifier_value": identifier.get("value"),
    }


def _item_rows(document: dict) -> list:
    rows = []
    for item in document.get("item") or []:
        ref = item.get("resource") or {}
        reference = ref.get("reference")
        identifier = ref.get("identifier") or {}
        if not (reference or identifier.get("value")):
            continue
        parsed = typed(reference, ITEM_TYPES)
        rows.append(
            LinkageItem(
                item_type=item.get("type"),
                reference_reference=reference,
                reference_type=parsed[0] if parsed else None,
                reference_id=parsed[1] if parsed else None,
                reference_identifier_system=identifier.get("system"),
                reference_identifier_value=identifier.get("value"),
            )
        )
    return rows


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by LinkageModel relationship name."""
    return {"items": _item_rows(document)}
