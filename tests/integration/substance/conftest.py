import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The substance's own scopes, plus the ones of the resources that point at a substance.
SUBSTANCE_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "substance",
        "medication",
        "medication_knowledge",
        "group",
        "specimen",
        "organization",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=SUBSTANCE_PERMS
    )
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
