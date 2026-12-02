import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user

# The adverse event's own scopes, plus the ones of the resources around it.
EVENT_PERMS = [
    f"{resource}:{action}"
    for resource in (
        "adverse_event",
        "patient",
        "practitioner",
        "practitioner_role",
        "organization",
        "location",
        "condition",
        "medication",
        "substance",
        "related_person",
        "group",
        "provenance",
        "research_study",
    )
    for action in ("create", "read", "update", "delete")
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(permissions=EVENT_PERMS)
    yield
    app.dependency_overrides[get_current_user] = make_test_user()
