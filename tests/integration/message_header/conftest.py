import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The header's own scopes, plus the ones of the resources around it.
HEADER_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "message_header",
        "practitioner",
        "practitioner_role",
        "organization",
        "device",
        "patient",
        "condition",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=HEADER_PERMS
    )
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
