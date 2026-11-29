"""FHIR R4 conformance for `to_fhir_account()`, checked against google-fhir-r4.

See tests/conformance/support.py for why this exists and what it does not cover.

Account is stored content-based: the resource lives whole in AccountModel.content, and
to_fhir_account() only stamps `id` and `meta` onto it. So each case below is a `content` document
as the write path would store it, run through the real read mapper.
"""

import datetime as dt

import pytest

from app.fhir.mappers.account import to_fhir_account
from app.models.account import AccountModel
from tests.integration.account.support import full_body

from .support import assert_valid, fhir_json_text

pb2 = pytest.importorskip(
    "google.fhir.r4.proto.core.resources.account_pb2",
    reason="google-fhir-r4 is a dev-only dependency",
)

D = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
BASE = {"status": "active"}
IDS = {
    "patient": 10001,
    "organization": 190001,
    "location": 230000,
    "coverage": 240000,
    "parent": 690000,
}
FULL = {k: v for k, v in full_body(IDS).items() if k != "resourceType"}


def _account(content: dict, **overrides) -> AccountModel:
    fields = {
        "account_id": 690000,
        "tenant_id": "org-test",
        "created_by": "u-test",
        "created_at": D,
        "content": content,
    }
    fields.update(overrides)
    return AccountModel(**fields)


CASES = {
    "minimal": _account(BASE),
    "full": _account(FULL),
    "updated_by_and_updated_at": _account(BASE, updated_by="u-2", updated_at=D),
    **{
        f"status_{s}": _account({"status": s})
        for s in ("active", "inactive", "entered-in-error", "on-hold", "unknown")
    },
    # every element of the full document on its own
    **{
        f"element_{name}": _account({**BASE, name: value})
        for name, value in FULL.items()
        if name not in BASE
    },
}


@pytest.mark.parametrize("name", CASES)
def test_account_is_valid_r4(name):
    assert_valid(pb2.Account, to_fhir_account(CASES[name]))


def test_mapper_serves_content_unchanged():
    served = to_fhir_account(_account(BASE))
    content = {
        k: v for k, v in served.items() if k not in ("resourceType", "id", "meta")
    }
    assert content == BASE
    assert served["resourceType"] == "Account" and served["id"] == "690000"


@pytest.mark.parametrize(
    ("label", "broken"),
    [
        ("bad status", {"status": "closed"}),
        ("misspelled element", {"nmae": "x"}),
        ("name as list", {"name": ["a"]}),
        ("owner as a string", {"owner": "Organization/1"}),
        ("bad period", {"servicePeriod": {"start": "yesterday"}}),
        ("coverage without coverage", {"coverage": [{"priority": 1}]}),
        ("guarantor without party", {"guarantor": [{"onHold": True}]}),
        ("zero priority", {"coverage": [{"coverage": {}, "priority": 0}]}),
    ],
)
def test_validator_rejects_invalid_fhir(label, broken):
    from google.fhir.r4 import json_format

    payload = {"resourceType": "Account", "id": "690000", **BASE, **broken}
    with pytest.raises(Exception):  # noqa: B017 - the library raises several types
        json_format.json_fhir_string_to_proto(
            fhir_json_text(payload), pb2.Account, validate=True
        )
