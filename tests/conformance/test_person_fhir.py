"""FHIR R4 conformance for `to_fhir_person()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Person is stored content-based: the resource lives whole in PersonModel.content, and
to_fhir_person() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.person import to_fhir_person
from app.models.person import PersonModel
from tests.integration.person.support import full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.person_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
IDS = {
    "patient": 10001,
    "practitioner": 30001,
    "related": 300001,
    "person": 860001,
    "organization": 190001,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _person(content: dict, **overrides) -> PersonModel:
    fields = {
        "person_id": 860000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return PersonModel(**fields)


CASES = {
    "minimal": _person({}),
    "full": _person(FULL),
    "updated_by_and_updated_at": _person({}, updated_by="u-2", updated_at=D),
    **{
        f"gender_{g}": _person({"gender": g})
        for g in ("male", "female", "other", "unknown")
    },
    **{
        f"assurance_{a}": _person(
            {"link": [{"target": {"display": "x"}, "assurance": a}]}
        )
        for a in ("level1", "level2", "level3", "level4")
    },
    # every element of the full document on its own
    **{f"element_{name}": _person({name: value}) for name, value in FULL.items()},
}


@pytest.mark.parametrize("name", CASES)
def test_person_is_valid_r4(name):
    assert_valid(pb2.Person, to_fhir_person(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_person(_person(FULL))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == FULL
    assert served["resourceType"] == "Person"
    assert served["id"] == "860000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad gender", {"gender": "m"}),
        ("bad assurance", {"link": [{"target": {"display": "x"}, "assurance": "l9"}]}),
        ("link without target", {"link": [{"assurance": "level1"}]}),
        ("misspelled element", {"sex": "male"}),
        ("name as a string", {"name": "Peter"}),
        ("bad date", {"birthDate": "yesterday"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Person", "id": "860000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Person, validate=True
        )
