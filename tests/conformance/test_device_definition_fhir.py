"""FHIR R4 conformance for `to_fhir_device_definition()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

DeviceDefinition is stored content-based: the resource lives whole in DeviceDefinitionModel.content, and
to_fhir_device_definition() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.device_definition import to_fhir_device_definition
from app.models.device_definition import DeviceDefinitionModel
from tests.integration.device_definition.support import full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.device_definition_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {"modelNumber": "IP-200"}
FULL = {
    k: v
    for k, v in full_body({"organization": 190001, "parent": 970001}).items()
    if k != "resourceType"
}


def _definition(content: dict, **overrides) -> DeviceDefinitionModel:
    fields = {
        "device_definition_id": 970000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return DeviceDefinitionModel(**fields)


CASES = {
    "empty": _definition({}),
    "minimal": _definition(BASE),
    "full": _definition(FULL),
    "updated_by_and_updated_at": _definition(BASE, updated_by="u-2", updated_at=D),
    **{
        f"name_{n}": _definition({"deviceName": [{"name": "Pump", "type": n}]})
        for n in (
            "udi-label-name",
            "user-friendly-name",
            "patient-reported-name",
            "manufacturer-name",
            "model-name",
            "other",
        )
    },
    "manufacturer_string": _definition({"manufacturerString": "Acme Medical"}),
    "manufacturer_reference": _definition(
        {"manufacturerReference": {"reference": "Organization/190001"}}
    ),
    "parent_by_identifier": _definition(
        {"parentDevice": {"identifier": {"system": "urn:d", "value": "D-1"}}}
    ),
    # every top-level element of the full document on its own
    **{
        f"element_{name}": _definition({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_device_definition_is_valid_r4(name):
    assert_valid(pb2.DeviceDefinition, to_fhir_device_definition(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_device_definition(_definition(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "DeviceDefinition"
    assert served["id"] == "970000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad device name type", {"deviceName": [{"name": "x", "type": "nickname"}]}),
        ("device name without a type", {"deviceName": [{"name": "x"}]}),
        ("device name without a name", {"deviceName": [{"type": "other"}]}),
        (
            "udi without an issuer",
            {
                "udiDeviceIdentifier": [
                    {"deviceIdentifier": "1", "jurisdiction": "urn:j"}
                ]
            },
        ),
        ("capability without a type", {"capability": [{"description": []}]}),
        ("property without a type", {"property": [{"valueCode": []}]}),
        ("material without a substance", {"material": [{"alternate": True}]}),
        ("misspelled element", {"modelNumbr": "x"}),
        ("parentDevice as a string", {"parentDevice": "DeviceDefinition/1"}),
        ("version as a string", {"version": "2.1"}),
        ("url as a number", {"url": 1}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "DeviceDefinition", "id": "970000", **BASE, **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.DeviceDefinition, validate=True
        )
