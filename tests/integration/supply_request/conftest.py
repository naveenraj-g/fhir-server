import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The supply request's own scopes, plus the ones of the resources around it.
SUPPLY_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "supply_request",
        "patient",
        "practitioner",
        "practitioner_role",
        "organization",
        "location",
        "healthcare_service",
        "device",
        "related_person",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=SUPPLY_PERMS
    )
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
