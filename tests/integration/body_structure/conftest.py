import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The body structure's own scopes, plus the ones of the resources around it.
BODY_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "body_structure",
        "patient",
        "practitioner",
        "practitioner_role",
        "organization",
        "condition",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(permissions=BODY_PERMS)
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
