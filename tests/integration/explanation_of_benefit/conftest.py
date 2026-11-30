import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The explanation of benefit's own scopes, plus the ones of the resources around it.
EOB_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "explanation_of_benefit",
        "claim",
        "claim_response",
        "coverage",
        "patient",
        "practitioner",
        "practitioner_role",
        "organization",
        "location",
        "encounter",
        "related_person",
        "device",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(permissions=EOB_PERMS)
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
