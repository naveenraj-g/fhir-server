"""Real Coverages for the tests of the resources that can reference one.

A relative `Coverage/<id>` is existence-checked on write (see
app/repository/_reference_check.py). Some suites refer to coverages by literal ids
(`Coverage/9`, `Coverage/240001`), so this creates Coverages with exactly those public ids (the
suite simulates sequences with a process-wide counter in tests/conftest.py, which is set before
each create and cleared afterwards). A test that needs a Coverage that does *not* exist uses a
far-away id such as `Coverage/999999`.
"""

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

COVERAGES_URL = "/api/fhir/v1/coverages/"
SEEDED_IDS = (9, 240001)
_MINIMAL = {
    "status": "active",
    "beneficiary": {"display": "seeded"},
    "payor": [{"display": "seeded"}],
}


async def seed_coverages(client, ids: tuple[int, ...] = SEEDED_IDS) -> list[int]:
    """Create one minimal Coverage per id in the default test org, whatever the current test
    user may do, and leave that user as it was."""
    from tests.conftest import _seq_counters

    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=["coverage:create"]
    )
    try:
        for coverage_id in ids:
            _seq_counters["coverage_pub_seq"] = coverage_id - 1
            resp = await client.post(COVERAGES_URL, json=_MINIMAL)
            assert resp.status_code == 201, resp.text
            assert int(resp.json()["id"]) == coverage_id, resp.text
    finally:
        _seq_counters.pop("coverage_pub_seq", None)
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
    return list(ids)
