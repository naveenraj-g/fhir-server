"""
FHIR Device document -> search index. The only write-side mapper.

Device's whole resource is stored verbatim in DeviceModel.content; this module derives every
*other* column and child row from it - exactly the values the FHIR R4 Device search parameters
filter on (https://www.hl7.org/fhir/R4/device.html#search), nothing more. See DeviceModel's
docstring for the parameter -> storage table; the shared builders are in
app.repository._content_index.

Works on the plain FHIR JSON dict (the validated document that is also stored), so create and
patch share one path: both hand over the full post-write document.
"""

from __future__ import annotations

from app.fhir.search import normalize
from app.models.device import (
    DeviceIdentifier,
    DeviceName,
    DeviceStatus,
    DeviceType,
    DeviceUdi,
)
from app.repository._content_index import identifier_rows, reference_columns, type_rows

# (R4 element, index column prefix, the one resource type it may name)
_REFERENCES = (
    ("patient", "patient", "Patient"),
    ("owner", "owner", "Organization"),
    ("location", "location", "Location"),
)


def _status(code: str | None) -> DeviceStatus | None:
    """The enum member for a status code; None for an unknown one (only possible when
    validation is switched off), which the column cannot hold."""
    return next((s for s in DeviceStatus if s.value == code), None)


def index_columns(document: dict) -> dict:
    """Search columns on the device row itself."""
    manufacturer = document.get("manufacturer")
    model_number = document.get("modelNumber")
    columns = {
        "status": _status(document.get("status")),
        "manufacturer": manufacturer,
        "manufacturer_norm": normalize(manufacturer),
        "model_number": model_number,
        "model_number_norm": normalize(model_number),
        "url": document.get("url"),
    }
    for element, prefix, resource_type in _REFERENCES:
        columns.update(reference_columns(prefix, document.get(element), resource_type))
    return columns


def _names(document: dict) -> list[str]:
    """Every string `device-name` reads: deviceName.name, type.coding.display, type.text."""
    concept = document.get("type") or {}
    names = [n.get("name") for n in document.get("deviceName") or []]
    names += [c.get("display") for c in concept.get("coding") or []]
    names.append(concept.get("text"))
    return [n for n in names if n]


def index_rows(document: dict) -> dict[str, list]:
    """Child index rows, keyed by DeviceModel relationship name."""
    concept = document.get("type")
    return {
        "identifiers": [
            r
            for i in document.get("identifier") or []
            for r in identifier_rows(DeviceIdentifier, i)
        ],
        "types": type_rows(DeviceType, concept) if concept else [],
        "names": [DeviceName(name=n, name_norm=normalize(n)) for n in _names(document)],
        "udis": [
            DeviceUdi(
                carrier_hrf=u.get("carrierHRF"),
                carrier_hrf_norm=normalize(u.get("carrierHRF")),
                device_identifier=u.get("deviceIdentifier"),
                device_identifier_norm=normalize(u.get("deviceIdentifier")),
            )
            for u in document.get("udiCarrier") or []
            if u.get("carrierHRF") or u.get("deviceIdentifier")
        ],
    }
