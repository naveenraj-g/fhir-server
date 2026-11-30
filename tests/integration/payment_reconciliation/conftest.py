import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The reconciliation's own scopes, plus the ones of the resources around it.
RECON_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "payment_reconciliation",
        "payment_notice",
        "task",
        "organization",
        "practitioner",
        "practitioner_role",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(permissions=RECON_PERMS)
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
