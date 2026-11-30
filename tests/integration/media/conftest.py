import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The media record's own scopes, plus the ones of the resources around it.
MEDIA_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "media",
        "patient",
        "practitioner",
        "practitioner_role",
        "organization",
        "encounter",
        "service_request",
        "diagnostic_report",
        "clinical_impression",
        "observation",
        "medication_knowledge",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(permissions=MEDIA_PERMS)
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
