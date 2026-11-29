import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The audit event's own scopes, plus the ones of the resources around it. `update` and `delete`
# are granted on purpose: there is nothing they could unlock.
AUDIT_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "audit_event",
        "patient",
        "practitioner",
        "organization",
        "observation",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(permissions=AUDIT_PERMS)
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
