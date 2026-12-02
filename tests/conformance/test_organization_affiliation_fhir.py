"""FHIR R4 conformance for `to_fhir_organization_affiliation()`, checked against
google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

OrganizationAffiliation is stored content-based: the resource lives whole in
OrganizationAffiliationModel.content, and to_fhir_organization_affiliation() only stamps `id`
and `meta` onto it. So each case below is a `content` document as the write path would store
it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.organization_affiliation import (
    to_fhir_organization_affiliation,
)
from app.models.organization_affiliation import OrganizationAffiliationModel
from tests.integration.organization_affiliation.support import full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.organization_affiliation_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
IDS = {
    "primary": 190001,
    "participating": 190002,
    "network": 190003,
    "location": 230001,
    "service": 150001,
    "endpoint": 620001,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _affiliation(content: dict, **overrides) -> OrganizationAffiliationModel:
    fields = {
        "organization_affiliation_id": 870000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return OrganizationAffiliationModel(**fields)


CASES = {
    "minimal": _affiliation({}),
    "full": _affiliation(FULL),
    "updated_by_and_updated_at": _affiliation({}, updated_by="u-2", updated_at=D),
    "inactive": _affiliation({"active": False}),
    "open_period": _affiliation({"period": {"start": "2026-01-01"}}),
    # every element of the full document on its own
    **{f"element_{name}": _affiliation({name: value}) for name, value in FULL.items()},
}


@pytest.mark.parametrize("name", CASES)
def test_organization_affiliation_is_valid_r4(name):
    assert_valid(
        pb2.OrganizationAffiliation, to_fhir_organization_affiliation(CASES[name])
    )


def test_mapper_serves_content_unchanged():
    served = to_fhir_organization_affiliation(_affiliation(FULL))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == FULL
    assert served["resourceType"] == "OrganizationAffiliation"
    assert served["id"] == "870000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("misspelled element", {"role": [{"text": "x"}]}),
        ("organization as a string", {"organization": "Organization/1"}),
        ("network as an object", {"network": {"display": "x"}}),
        ("active as text", {"active": "yes"}),
        ("bad period date", {"period": {"start": "soon"}}),
        ("telecom as a string", {"telecom": "555-9988"}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "OrganizationAffiliation", "id": "870000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.OrganizationAffiliation, validate=True
        )
