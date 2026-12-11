"""The default medical record number (MRN) a new Patient gets.

Until an organization has its own MRN preferences, a Patient's MRN is simply
its public id (`Patient.id`). When those preferences exist they replace
`with_default_mrn()` at this one place; nothing else needs to change.

The MRN is an ordinary FHIR Identifier (https://hl7.org/fhir/R4/datatypes.html#Identifier)
typed with the v2 "MR" code, so it is stored in `content` and indexed like any
identifier the client sent: `identifier=<system>|10001` and
`identifier:of-type=<type system>|MR|10001` both find it.
"""

from __future__ import annotations

MRN_SYSTEM = "https://fhir-server.dev/fhir/identifier-system/mrn"
_TYPE_SYSTEM = "http://terminology.hl7.org/CodeSystem/v2-0203"
_TYPE_CODE = "MR"


def has_mrn(document: dict) -> bool:
    """True when the resource already carries an MR-typed identifier."""
    for identifier in document.get("identifier") or []:
        codings = ((identifier or {}).get("type") or {}).get("coding") or []
        if any(
            (c or {}).get("system") == _TYPE_SYSTEM and (c or {}).get("code") == _TYPE_CODE
            for c in codings
        ):
            return True
    return False


def with_default_mrn(document: dict, public_id: int | str) -> dict:
    """A copy of `document` with the default MRN added, unless the client
    already sent one (an MR identifier they chose is never overwritten)."""
    if has_mrn(document):
        return document
    mrn = {
        "use": "usual",
        "type": {
            "coding": [
                {
                    "system": _TYPE_SYSTEM,
                    "code": _TYPE_CODE,
                    "display": "Medical record number",
                }
            ]
        },
        "system": MRN_SYSTEM,
        "value": str(public_id),
    }
    return {**document, "identifier": [*(document.get("identifier") or []), mrn]}
