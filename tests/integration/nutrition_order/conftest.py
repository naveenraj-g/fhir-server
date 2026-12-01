import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The nutrition order's own scopes, plus the ones of the resources around it.
ORDER_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "nutrition_order",
        "patient",
        "practitioner",
        "practitioner_role",
        "organization",
        "encounter",
        "allergy_intolerance",
        "observation",
        "diagnostic_report",
        "care_plan",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(permissions=ORDER_PERMS)
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
