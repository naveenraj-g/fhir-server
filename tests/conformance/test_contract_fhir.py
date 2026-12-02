"""FHIR R4 conformance for `to_fhir_contract()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Contract is stored content-based: the resource lives whole in ContractModel.content, and
to_fhir_contract() only stamps `id` and `meta` onto it. So each case below is a `content`
document as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.contract import to_fhir_contract
from app.models.contract import ContractModel
from tests.integration.contract.support import contract_body, full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.contract_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {k: v for k, v in contract_body().items() if k != "resourceType"}
IDS = {
    "practitioner": 30001,
    "organization": 190001,
    "location": 230001,
    "patient": 10001,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}
STATUSES = (
    "amended",
    "appended",
    "cancelled",
    "disputed",
    "entered-in-error",
    "executable",
    "executed",
    "negotiable",
    "offered",
    "policy",
    "rejected",
    "renewed",
    "revoked",
    "resolved",
    "terminated",
)


def _contract(content: dict, **overrides) -> ContractModel:
    fields = {
        "contract_id": 940000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return ContractModel(**fields)


CASES = {
    "minimal": _contract(BASE),
    "full": _contract(FULL),
    "updated_by_and_updated_at": _contract(BASE, updated_by="u-2", updated_at=D),
    **{f"status_{s}": _contract({**BASE, "status": s}) for s in STATUSES},
    # every optional element of the full document on its own
    **{
        f"element_{name}": _contract({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_contract_is_valid_r4(name):
    assert_valid(pb2.Contract, to_fhir_contract(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_contract(_contract(FULL))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == FULL
    assert served["resourceType"] == "Contract"
    assert served["id"] == "940000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {**BASE, "status": "signed"}),
        ("misspelled element", {**BASE, "topicName": "x"}),
        ("subject as an object", {**BASE, "subject": {"display": "x"}}),
        ("authority as an object", {**BASE, "authority": {"display": "x"}}),
        ("bad issued", {**BASE, "issued": "yesterday"}),
        ("signer without a party", {**BASE, "signer": [{"type": {"code": "x"}}]}),
        ("url as a number", {**BASE, "url": 5}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Contract", "id": "940000", **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Contract, validate=True
        )
