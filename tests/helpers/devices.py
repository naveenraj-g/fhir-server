"""Real Devices for the tests of the resources that can reference one.

A relative `Device/<id>` is existence-checked on write (see app/repository/_reference_check.py).
Many suites refer to devices by small literal ids (`Device/5`, `Device/12`), so this creates
Devices with exactly those public ids (the suite simulates sequences with a process-wide counter in
tests/conftest.py, which is set before each create and cleared afterwards, so devices a test
creates itself still start at 630000). A test that needs a Device that does *not* exist uses a
far-away id such as `Device/999999`.
"""

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

DEVICES_URL = "/api/fhir/v1/devices/"
SEEDED_IDS = (1, 2, 3, 5, 6, 7, 9, 12, 13, 77, 580001)


async def seed_devices(client, ids: tuple[int, ...] = SEEDED_IDS) -> list[int]:
    """Create one minimal Device per id in the default test org, whatever the current test user
    may do, and leave that user as it was."""
    from tests.conftest import _seq_counters

    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=["device:create"]
    )
    try:
        for device_id in ids:
            _seq_counters["device_pub_seq"] = device_id - 1
            resp = await client.post(DEVICES_URL, json={})
            assert resp.status_code == 201, resp.text
            assert int(resp.json()["id"]) == device_id, resp.text
    finally:
        _seq_counters.pop("device_pub_seq", None)
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
    return list(ids)
