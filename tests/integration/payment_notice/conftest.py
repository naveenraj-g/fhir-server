import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The payment notice's own scopes, plus the ones of the resources around it.
NOTICE_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "payment_notice",
        "claim",
        "claim_response",
        "organization",
        "practitioner",
        "practitioner_role",
        "patient",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=NOTICE_PERMS
    )
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
