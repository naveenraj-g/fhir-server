import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The imaging study's own scopes, plus the ones of the resources around it.
STUDY_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "imaging_study",
        "patient",
        "practitioner",
        "practitioner_role",
        "organization",
        "encounter",
        "endpoint",
        "service_request",
        "charge_item",
        "clinical_impression",
        "observation",
        "provenance",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(permissions=STUDY_PERMS)
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
