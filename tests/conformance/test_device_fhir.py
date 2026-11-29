"""FHIR R4 conformance for `to_fhir_device()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Device is stored content-based: the resource lives whole in DeviceModel.content, and
to_fhir_device() only stamps `id` and `meta` onto it. So each case below is a `content` document
as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.device import to_fhir_device
from app.models.device import DeviceModel

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.device_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)


def _device(content: dict, **overrides) -> DeviceModel:
    fields = {
        "device_id": 630000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return DeviceModel(**fields)


FULL = {
    "identifier": [{"system": "https://fhir-server.dev/ids", "value": "A-1"}],
    "definition": {"reference": "DeviceDefinition/1"},
    "udiCarrier": [
        {
            "deviceIdentifier": "00844588003288",
            "issuer": "https://fhir-server.dev/udi/gs1",
            "jurisdiction": "https://fhir-server.dev/udi/in",
            "carrierAIDC": "aGVsbG8=",
            "carrierHRF": "(01)00844588003288",
            "entryType": "barcode",
        }
    ],
    "status": "active",
    "statusReason": [{"text": "in service"}],
    "distinctIdentifier": "D-1",
    "manufacturer": "Acme",
    "manufactureDate": "2026-01-15",
    "expirationDate": "2028-12-31T00:00:00Z",
    "lotNumber": "L1",
    "serialNumber": "S1",
    "deviceName": [{"name": "Pump", "type": "user-friendly-name"}],
    "modelNumber": "M1",
    "partNumber": "P1",
    "type": {"coding": [{"system": "http://snomed.info/sct", "code": "430033006"}]},
    "specialization": [{"systemType": {"text": "network"}, "version": "1"}],
    "version": [{"type": {"text": "firmware"}, "value": "2.1"}],
    "property": [
        {
            "type": {"text": "rate"},
            "valueQuantity": [{"value": 5, "unit": "mL/h"}],
            "valueCode": [{"text": "x"}],
        }
    ],
    "patient": {"reference": "Patient/10001"},
    "owner": {"reference": "Organization/190001"},
    "contact": [{"system": "phone", "value": "1"}],
    "location": {"reference": "Location/230000"},
    "url": "https://fhir-server.dev/devices/1",
    "note": [{"text": "n"}],
    "safety": [{"text": "MR unsafe"}],
    "parent": {"reference": "Device/630001"},
    "extension": [{"url": "https://fhir-server.dev/ext", "valueString": "x"}],
}

CASES = {
    "minimal": _device({}),
    "full": _device(FULL),
    "updated_by_and_updated_at": _device({}, updated_by="u-other", updated_at=D),
    **{
        f"status_{s}": _device({"status": s})
        for s in ("active", "inactive", "entered-in-error", "unknown")
    },
    **{
        f"name_type_{t}": _device({"deviceName": [{"name": "n", "type": t}]})
        for t in (
            "udi-label-name",
            "user-friendly-name",
            "patient-reported-name",
            "manufacturer-name",
            "model-name",
            "other",
        )
    },
    **{
        f"element_{key}": _device({key: value})
        for key, value in FULL.items()
        if key != "extension"
    },
}


@pytest.mark.parametrize("name", CASES)
def test_device_is_valid_r4(name):
    assert_valid(pb2.Device, to_fhir_device(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_device(_device(FULL))
    assert {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    } == FULL
    assert served["resourceType"] == "Device" and served["id"] == "630000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("status as object", {"status": {"code": "active"}}),
        ("misspelled element", {"modelNo": "x"}),
        ("manufacturer as list", {"manufacturer": ["a"]}),
        ("device name without name", {"deviceName": [{"type": "other"}]}),
        ("version without value", {"version": [{"type": {"text": "x"}}]}),
        ("bad date", {"manufactureDate": "yesterday"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Device", "id": "630000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Device, validate=True
        )
