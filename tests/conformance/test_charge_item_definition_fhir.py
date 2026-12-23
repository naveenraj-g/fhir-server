"""FHIR R5 conformance for `to_fhir_charge_item_definition()`.

ChargeItemDefinition is the one resource this server serves in FHIR R5 (app/fhir/versions.py), and
google-fhir-r4 - the oracle every other file in this folder uses - only knows R4. Two checks stand
in for it:

* HL7's R5 JSON schema (app/fhir/spec/r5/fhir.schema.json, built by scripts/build_r5_spec.py from
  HL7's R5 schema and the R5 StructureDefinition) - always run;
* the HL7 validator sidecar in its FHIR 5.0.0 session, which reads the real R5 definitions - the
  independent oracle; skipped when the sidecar (or the R5 terminology server it asks) is not
  reachable.

The resource is stored content-based: it lives whole in the row's `content`, and the read mapper
only stamps `id` and `meta` onto it. So each case below is a `content` document as the write path
would store it, run through the real read mapper.
"""

import datetime as dt
import json

import httpx
import pytest

from app.core.config import settings
from app.fhir.input_payload import strip_server_managed
from app.fhir.mappers.charge_item_definition import to_fhir_charge_item_definition
from app.fhir.validation.base_r4 import validate_base_r4
from app.fhir.validation.java_validator import (
    JavaValidatorUnavailable,
    validate_via_java,
)
from app.models.charge_item_definition import ChargeItemDefinitionModel
from tests.integration.charge_item_definition.support import full_body

from .support import fhir_json_text

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {
    "url": "https://fhir-server.dev/fhir/ChargeItemDefinition/1",
    "status": "active",
}
FULL = {
    k: v
    for k, v in full_body({"organization": 190001, "medication": 250000}).items()
    if k != "resourceType"
}


def _definition(content: dict, **overrides) -> ChargeItemDefinitionModel:
    fields = {
        "charge_item_definition_id": 710000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return ChargeItemDefinitionModel(**fields)


CASES = {
    "minimal": _definition(BASE),
    "status_only": _definition({"status": "draft"}),
    "full": _definition(FULL),
    "updated_by_and_updated_at": _definition(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _definition({**BASE, "status": s})
        for s in ("draft", "active", "retired", "unknown")
    },
    **{
        f"price_{t}": _definition(
            {**BASE, "propertyGroup": [{"priceComponent": [{"type": t}]}]}
        )
        for t in ("base", "surcharge", "deduction", "discount", "tax", "informational")
    },
    **{
        f"instance_{t}": _definition({**BASE, "instance": [{"reference": f"{t}/1"}]})
        for t in (
            "Medication",
            "Substance",
            "Device",
            "DeviceDefinition",
            "ActivityDefinition",
            "PlanDefinition",
            "HealthcareService",
        )
    },
    "applicability_with_every_element": _definition(
        {
            **BASE,
            "applicability": [
                {
                    "condition": {
                        "description": "adults",
                        "language": "text/fhirpath",
                        "expression": "true",
                    },
                    "effectivePeriod": {"start": "2026-01-01", "end": "2026-12-31"},
                    "relatedArtifact": {"type": "documentation", "display": "Circular"},
                },
                {"effectivePeriod": {"start": "2028-01-01"}},
            ],
        }
    ),
    # every top-level element of the full document on its own
    **{
        f"element_{name}": _definition({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


def _served(case: str) -> dict:
    return strip_server_managed(
        json.loads(fhir_json_text(to_fhir_charge_item_definition(CASES[case])))
    )


@pytest.mark.parametrize("name", CASES)
def test_charge_item_definition_is_valid_r5_schema(name):
    assert validate_base_r4("ChargeItemDefinition", _served(name)) == []


def test_mapper_serves_content_unchanged_and_names_r5():
    served = to_fhir_charge_item_definition(_definition(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "ChargeItemDefinition"
    assert served["id"] == "710000"
    assert served["meta"]["profile"] == [
        "http://hl7.org/fhir/StructureDefinition/ChargeItemDefinition|5.0.0"
    ]


BROKEN = [
    ("bad status", {"status": "live"}),
    ("misspelled element", {"titel": "x"}),
    ("title as a number", {"title": 1}),
    ("R4 top-level effectivePeriod", {"effectivePeriod": {"start": "2026-01-01"}}),
    (
        "R4 applicability shape",
        {"applicability": [{"description": "d", "expression": "true"}]},
    ),
    ("bad price type", {"propertyGroup": [{"priceComponent": [{"type": "free"}]}]}),
    ("price without type", {"propertyGroup": [{"priceComponent": [{}]}]}),
    (
        "related artifact without type",
        {"applicability": [{"relatedArtifact": {"display": "x"}}]},
    ),
    ("instance as a string", {"instance": ["Medication/1"]}),
]


@pytest.mark.parametrize(("label", "broken"), BROKEN, ids=[b[0] for b in BROKEN])
def test_r5_schema_rejects_invalid_fhir(label, broken):
    """Without this, a schema that quietly stopped checking would leave every case above
    passing while checking nothing."""
    payload = {"resourceType": "ChargeItemDefinition", **BASE, **broken}
    assert validate_base_r4("ChargeItemDefinition", payload), label


# -- the HL7 validator, FHIR 5.0.0 ----------------------------------------------------------


def _sidecar_up() -> bool:
    cfg = settings.fhir_validation.java_validator
    try:
        return (
            httpx.get(f"{cfg.base_url}/validator/version", timeout=2).status_code == 200
        )
    except httpx.HTTPError:
        return False


needs_sidecar = pytest.mark.skipif(
    not _sidecar_up(), reason="the HL7 validator sidecar is not reachable"
)


async def _java_errors(resource: dict) -> list[dict]:
    try:
        return await validate_via_java(
            "ChargeItemDefinition",
            resource,
            profile_url="http://hl7.org/fhir/StructureDefinition/ChargeItemDefinition",
            version="5.0.0",
        )
    except (JavaValidatorUnavailable, httpx.HTTPError) as exc:
        pytest.skip(f"the HL7 validator could not run an R5 validation: {exc}")


@needs_sidecar
@pytest.mark.parametrize("name", CASES)
async def test_charge_item_definition_is_valid_r5_per_the_hl7_validator(name):
    errors = await _java_errors(_served(name))
    assert errors == [], (name, errors)


@needs_sidecar
@pytest.mark.parametrize(("label", "broken"), BROKEN, ids=[b[0] for b in BROKEN])
async def test_hl7_validator_rejects_invalid_fhir(label, broken):
    payload = {"resourceType": "ChargeItemDefinition", **BASE, **broken}
    assert await _java_errors(payload), label
