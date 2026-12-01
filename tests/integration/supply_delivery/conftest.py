import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The supply delivery's own scopes, plus the ones of the resources around it.
DELIVERY_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "supply_delivery",
        "supply_request",
        "charge_item",
        "patient",
        "practitioner",
        "practitioner_role",
        "organization",
        "location",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=DELIVERY_PERMS
    )
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
