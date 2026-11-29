"""Real Accounts for the tests of the resources that can reference one.

A relative `Account/<id>` is existence-checked on write (see
app/repository/_reference_check.py). Some suites refer to accounts by literal ids
(`Account/7`), so this creates Accounts with exactly those public ids (the suite simulates
sequences with a process-wide counter in tests/conftest.py, which is set before each create and
cleared afterwards). A test that needs an Account that does *not* exist uses a far-away id such
as `Account/999999`.
"""

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

ACCOUNTS_URL = "/api/fhir/v1/accounts/"
SEEDED_IDS = (7,)
_MINIMAL = {"status": "active"}


async def seed_accounts(client, ids: tuple[int, ...] = SEEDED_IDS) -> list[int]:
    """Create one minimal Account per id in the default test org, whatever the current test user
    may do, and leave that user as it was."""
    from tests.conftest import _seq_counters

    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=["account:create"]
    )
    try:
        for account_id in ids:
            _seq_counters["account_pub_seq"] = account_id - 1
            resp = await client.post(ACCOUNTS_URL, json=_MINIMAL)
            assert resp.status_code == 201, resp.text
            assert int(resp.json()["id"]) == account_id, resp.text
    finally:
        _seq_counters.pop("account_pub_seq", None)
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
    return list(ids)
