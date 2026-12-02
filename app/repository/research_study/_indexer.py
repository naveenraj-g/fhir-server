"""
FHIR ResearchStudy document -> search index. The only write-side mapper.

ResearchStudy's whole resource is stored verbatim in ResearchStudyModel.content; this module
derives every *other* column and child row from it - exactly the values the FHIR R4 ResearchStudy
search parameters filter on (https://www.hl7.org/fhir/R4/researchstudy.html#search), nothing
more. See ResearchStudyModel's docstring for the parameter -> storage table; the shared builders
are in app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from functools import partial

from app.fhir.search import normalize
from app.models.research_study import (
    PRINCIPAL_INVESTIGATOR_TYPES,
    REFERENCE_PARAMS,
    SPONSOR_TYPES,
    TOKEN_PARAMS,
    ResearchStudyIdentifier,
    ResearchStudyReference,
    ResearchStudyStatus,
    ResearchStudyToken,
)
from app.repository._content_index import identifier_rows, period_bounds, type_rows

from ._shared import typed


def _status(code: str | None) -> ResearchStudyStatus | None:
    """The enum member; None for an unknown code (only possible when validation is switched
    off), which the column cannot hold."""
    return next((s for s in ResearchStudyStatus if s.value == code), None)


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
    """Search columns on the research study row itself."""
    period = document.get("period")
    start, end = period_bounds(period) if period else (None, None)
    title = document.get("title")
    return {
        "status": _status(document.get("status")),
        "title": title,
        "title_norm": normalize(title),
        "period_start": start,
        "period_end": end,
        **_ref_columns("sponsor", document.get("sponsor"), SPONSOR_TYPES),
        **_ref_columns(
            "principal_investigator",
            document.get("principalInvestigator"),
            PRINCIPAL_INVESTIGATOR_TYPES,
        ),
    }


def _reference_rows(param: str, resource_type: str, refs: list) -> list:
    rows = []
    for ref in refs:
        reference = ref.get("reference")
        identifier = ref.get("identifier") or {}
        if not (reference or identifier.get("value")):
            continue
        parsed = typed(reference, (resource_type,))
        rows.append(
            ResearchStudyReference(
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
    """Child index rows, keyed by ResearchStudyModel relationship name."""
    tokens = []
    for param, element in TOKEN_PARAMS.items():
        model = partial(ResearchStudyToken, param=param)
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
            for row in identifier_rows(ResearchStudyIdentifier, identifier)
        ],
        "tokens": tokens,
        "references": references,
    }
