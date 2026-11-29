"""Real Provenances for the tests of the resources that can reference one.

A relative `Provenance/<id>` is existence-checked on write (see
app/repository/_reference_check.py). Some suites refer to provenances by literal ids
(`Provenance/9`, `Provenance/270001`), so this creates Provenances with exactly those public ids
(the suite simulates sequences with a process-wide counter in tests/conftest.py, which is set
before each create and cleared afterwards). A test that needs a Provenance that does *not* exist
uses a far-away id such as `Provenance/999999`.
"""

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

PROVENANCES_URL = "/api/fhir/v1/provenances/"
SEEDED_IDS = (9, 270001)
_MINIMAL = {
    "target": [{"display": "seeded"}],
    "recorded": "2026-01-01T00:00:00Z",
    "agent": [{"who": {"display": "seeded"}}],
}


async def seed_provenances(client, ids: tuple[int, ...] = SEEDED_IDS) -> list[int]:
    """Create one minimal Provenance per id in the default test org, whatever the current test
    user may do, and leave that user as it was."""
    from tests.conftest import _seq_counters

    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=["provenance:create"]
    )
    try:
        for provenance_id in ids:
            _seq_counters["provenance_pub_seq"] = provenance_id - 1
            resp = await client.post(PROVENANCES_URL, json=_MINIMAL)
            assert resp.status_code == 201, resp.text
            assert int(resp.json()["id"]) == provenance_id, resp.text
    finally:
        _seq_counters.pop("provenance_pub_seq", None)
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
    return list(ids)
