import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The response's own scopes, plus the ones of the resources around it.
RESPONSE_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "coverage_eligibility_response",
        "coverage_eligibility_request",
        "coverage",
        "patient",
        "practitioner",
        "organization",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=RESPONSE_PERMS
    )
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
