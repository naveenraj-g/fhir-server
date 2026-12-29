"""Real DeviceDefinitions for the tests of the resources that can reference one.

A relative `DeviceDefinition/<id>` is existence-checked on write (see
app/repository/_reference_check.py). Some suites refer to a definition by a small literal id
(`DeviceDefinition/1`), so this creates DeviceDefinitions with exactly those public ids (the suite
simulates sequences with a process-wide counter in tests/conftest.py, which is set before each
create and cleared afterwards, so definitions a test creates itself still start at 970000). A test
that needs a DeviceDefinition that does *not* exist uses a far-away id such as
`DeviceDefinition/999999`.
"""

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

DEVICE_DEFINITIONS_URL = "/api/fhir/v1/device-definitions/"
SEEDED_IDS = (1,)


async def seed_device_definitions(
    client, ids: tuple[int, ...] = SEEDED_IDS
) -> list[int]:
    """Create one minimal DeviceDefinition per id in the default test org, whatever the current
    test user may do, and leave that user as it was."""
    from tests.conftest import _seq_counters

    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=["device_definition:create"]
    )
    try:
        for definition_id in ids:
            _seq_counters["device_definition_pub_seq"] = definition_id - 1
            resp = await client.post(DEVICE_DEFINITIONS_URL, json={})
            assert resp.status_code == 201, resp.text
            assert int(resp.json()["id"]) == definition_id, resp.text
    finally:
        _seq_counters.pop("device_definition_pub_seq", None)
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
    return list(ids)
