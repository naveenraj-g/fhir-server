"""Real Substances for the tests of the resources that can reference one.

A relative `Substance/<id>` is existence-checked on write (see
app/repository/_reference_check.py). Some suites refer to substances by literal ids
(`Substance/1`, `Substance/12345`), so this creates Substances with exactly those public ids (the
suite simulates sequences with a process-wide counter in tests/conftest.py, which is set before
each create and cleared afterwards, so substances a test creates itself still start at 640000). A
test that needs a Substance that does *not* exist uses a far-away id such as `Substance/999999`.
"""

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

SUBSTANCES_URL = "/api/fhir/v1/substances/"
SEEDED_IDS = (1, 2, 5, 77, 12345, 67890)


async def seed_substances(client, ids: tuple[int, ...] = SEEDED_IDS) -> list[int]:
    """Create one minimal Substance per id in the default test org, whatever the current test
    user may do, and leave that user as it was."""
    from tests.conftest import _seq_counters

    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=["substance:create"]
    )
    try:
        for substance_id in ids:
            _seq_counters["substance_pub_seq"] = substance_id - 1
            resp = await client.post(SUBSTANCES_URL, json={"code": {"text": "seeded"}})
            assert resp.status_code == 201, resp.text
            assert int(resp.json()["id"]) == substance_id, resp.text
    finally:
        _seq_counters.pop("substance_pub_seq", None)
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
    return list(ids)
