import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The provenance's own scopes, plus the ones of the resources around it.
PROVENANCE_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "provenance",
        "patient",
        "practitioner",
        "organization",
        "location",
        "observation",
        "device",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=PROVENANCE_PERMS
    )
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
