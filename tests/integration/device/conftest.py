import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The device's own scopes, plus the scopes the tests need to create the resources around it (its
# patient, owner, location) and the ones that point back at a device.
DEVICE_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "device",
        "patient",
        "organization",
        "location",
        "practitioner",
        "observation",
        "flag",
        "group",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=DEVICE_PERMS
    )
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
