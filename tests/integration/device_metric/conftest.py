import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The metric's own scopes, plus the ones of the resources around it.
METRIC_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "device_metric",
        "device",
        "patient",
        "observation",
        "media",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=METRIC_PERMS
    )
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
