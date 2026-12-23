"""ChargeItemDefinition is the one resource served in FHIR R5 (app/fhir/versions.py). What makes
that safe is checked here against the R5 definitions in app/fhir/spec/r5/ (built from hl7.org by
scripts/build_r5_spec.py): the version registry, the search parameters and their storage, the
`instance` targets, the status codes, and the migration that converted the stored R4 documents.
"""

import importlib.util
import json
from pathlib import Path

import pytest

import app.main  # noqa: F401 - imports every model and registry
from app.fhir.versions import R4, R5, RESOURCE_VERSIONS, fhir_version, resources_in
from app.models.charge_item_definition import INSTANCE_TYPES, ChargeItemDefinitionStatus
from app.repository.charge_item_definition.search import charge_item_definition_search

SPEC = Path(__file__).parents[2] / "app" / "fhir" / "spec" / "r5"


def _sd(name: str) -> dict:
    bundle = json.loads((SPEC / "structure-definitions.json").read_text("utf-8"))
    return next(e["resource"] for e in bundle["entry"] if e["resource"]["id"] == name)


def _element(resource: str, path: str) -> dict:
    return next(e for e in _sd(resource)["snapshot"]["element"] if e["id"] == path)


def test_version_registry():
    assert fhir_version("Patient") == R4
    assert fhir_version("ChargeItemDefinition") == R5
    assert resources_in(R5) == ["ChargeItemDefinition"]
    assert set(RESOURCE_VERSIONS.values()) == {R5}


def test_spec_files_are_the_r5_definitions():
    schema = json.loads((SPEC / "fhir.schema.json").read_text("utf-8"))
    assert schema["id"].startswith("http://hl7.org/fhir/json-schema/5.0")
    sd = _sd("ChargeItemDefinition")
    assert sd["fhirVersion"] == "5.0.0"
    # the published R5 schema still lists R4-era elements the R5 definition does not have
    properties = schema["definitions"]["ChargeItemDefinition"]["properties"]
    for stale in (
        "effectivePeriod",
        "topic",
        "author",
        "editor",
        "reviewer",
        "endorser",
    ):
        assert stale not in properties


def test_status_codes_are_r5_publication_status():
    codes = json.loads((SPEC / "codes.json").read_text("utf-8"))
    assert {s.value for s in ChargeItemDefinitionStatus} == set(
        codes["publication-status"]
    )
    binding = _element("ChargeItemDefinition", "ChargeItemDefinition.status")["binding"]
    assert binding["strength"] == "required"
    assert binding["valueSet"].startswith(
        "http://hl7.org/fhir/ValueSet/publication-status"
    )


def test_instance_targets_are_the_r5_element_targets():
    element = _element("ChargeItemDefinition", "ChargeItemDefinition.instance")
    allowed = {
        profile.rsplit("/", 1)[-1]
        for t in element["type"]
        for profile in t["targetProfile"]
    }
    assert set(INSTANCE_TYPES) == allowed
    assert len(INSTANCE_TYPES) == 7  # R4 allowed three: Medication, Substance, Device
    param = charge_item_definition_search().params["instance"]
    assert set(param.targets) == allowed


def test_effective_reads_the_applicability_period():
    """R5 moved `effectivePeriod` into `applicability`; `effective` follows it."""
    params = json.loads((SPEC / "search-parameters.json").read_text("utf-8"))["entry"]
    effective = next(
        e["resource"] for e in params if e["resource"]["code"] == "effective"
    )
    assert (
        "ChargeItemDefinition.applicability.effectivePeriod" in effective["expression"]
    )
    served = charge_item_definition_search().params["effective"]
    assert served.expression == "ChargeItemDefinition.applicability.effectivePeriod"


def test_every_r5_search_parameter_is_served():
    params = json.loads((SPEC / "search-parameters.json").read_text("utf-8"))["entry"]
    r5 = {
        e["resource"]["code"]: e["resource"]["type"]
        for e in params
        if "ChargeItemDefinition" in e["resource"]["base"]
    }
    served = {
        n: p.type
        for n, p in charge_item_definition_search().params.items()
        if not n.startswith("_")
    }
    assert {n: t for n, t in served.items() if n != "instance"} == r5
    assert served["instance"] == "reference"


def test_the_resource_model_has_no_r4_effective_columns():
    from app.models.charge_item_definition import ChargeItemDefinitionModel

    columns = set(ChargeItemDefinitionModel.__table__.columns.keys())
    assert not {"effective_start", "effective_end"} & columns


# -- the migration that converted the stored R4 documents -----------------------------------


def _migration():
    path = next(
        (Path(__file__).parents[2] / "migrations" / "versions").glob(
            "a8c2e5f1d397_*.py"
        )
    )
    spec = importlib.util.spec_from_file_location("charge_item_definition_r5", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


R4_DOCUMENT = {
    "url": "https://fhir-server.dev/fhir/ChargeItemDefinition/a",
    "status": "active",
    "effectivePeriod": {"start": "2026-01", "end": "2026-12-31"},
    "instance": [{"reference": "Medication/250001"}],
    "applicability": [
        {"description": "adult", "language": "text/fhirpath", "expression": "age > 18"},
        {"expression": "true"},
    ],
    "propertyGroup": [
        {
            "applicability": [{"language": "text/fhirpath", "expression": "x"}],
            "priceComponent": [
                {"type": "base", "amount": {"value": 1, "currency": "INR"}}
            ],
        }
    ],
}


def test_migration_converts_r4_to_valid_r5():
    from app.fhir.validation.base_r4 import validate_base_r4

    converted = _migration().convert(R4_DOCUMENT)
    assert "effectivePeriod" not in converted
    assert converted["applicability"] == [
        {
            "condition": {
                "description": "adult",
                "language": "text/fhirpath",
                "expression": "age > 18",
            },
            "effectivePeriod": {"start": "2026-01", "end": "2026-12-31"},
        },
        {
            "condition": {"expression": "true"},
            "effectivePeriod": {"start": "2026-01", "end": "2026-12-31"},
        },
    ]
    group = converted["propertyGroup"][0]
    assert group["applicability"] == [
        {"condition": {"language": "text/fhirpath", "expression": "x"}}
    ]
    assert group["priceComponent"] == R4_DOCUMENT["propertyGroup"][0]["priceComponent"]
    assert converted["instance"] == R4_DOCUMENT["instance"]
    assert (
        validate_base_r4(
            "ChargeItemDefinition",
            {"resourceType": "ChargeItemDefinition", **converted},
        )
        == []
    )


def test_migration_keeps_a_period_with_no_applicability_and_is_idempotent():
    migration = _migration()
    only_period = {"status": "draft", "effectivePeriod": {"start": "2026-03-05"}}
    converted = migration.convert(only_period)
    assert converted == {
        "status": "draft",
        "applicability": [{"effectivePeriod": {"start": "2026-03-05"}}],
    }
    assert migration.convert(converted) == converted
    assert migration.convert(migration.convert(R4_DOCUMENT)) == migration.convert(
        R4_DOCUMENT
    )
    plain = {"status": "active", "title": "x"}
    assert migration.convert(plain) == plain


@pytest.mark.parametrize(
    ("value", "low", "high"),
    [
        ("2026", "2026-01-01T00:00:00+00:00", "2027-01-01T00:00:00+00:00"),
        ("2026-12", "2026-12-01T00:00:00+00:00", "2027-01-01T00:00:00+00:00"),
        ("2026-12-31", "2026-12-31T00:00:00+00:00", "2027-01-01T00:00:00+00:00"),
    ],
)
def test_migration_period_bounds_equal_the_indexers(value, low, high):
    """The migration's frozen copy of the date arithmetic gives what the indexer gives."""
    from app.repository._content_index import period_bounds

    migration = _migration()
    start, end = migration._period_bounds({"start": value, "end": value})
    assert (start.isoformat(), end.isoformat()) == (low, high)
    assert (start, end) == period_bounds({"start": value, "end": value})
