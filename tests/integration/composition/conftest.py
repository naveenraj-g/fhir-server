import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The composition's own scopes, plus the ones of the resources around it.
COMPOSITION_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "composition",
        "patient",
        "practitioner",
        "organization",
        "encounter",
        "observation",
        "procedure",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=COMPOSITION_PERMS
    )
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
