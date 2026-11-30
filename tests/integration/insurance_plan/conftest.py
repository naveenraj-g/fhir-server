import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The insurance plan's own scopes, plus the ones of the resources around it.
PLAN_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "insurance_plan",
        "organization",
        "endpoint",
        "location",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(permissions=PLAN_PERMS)
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
