import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.devices import seed_devices

# The flag's own scopes, plus the scopes the tests need to create the resources around it (its
# subject, encounter, author) and the ones to look at what points back at it.
FLAG_PERMS = [
    "flag:create",
    "flag:read",
    "flag:update",
    "flag:delete",
    "patient:create",
    "patient:read",
    "group:create",
    "group:read",
    "organization:create",
    "organization:read",
    "practitioner:create",
    "practitioner:read",
    "location:create",
    "location:read",
    "medication:create",
    "medication:read",
    "encounter:create",
    "encounter:read",
    "detected_issue:create",
    "detected_issue:read",
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(permissions=FLAG_PERMS)
    yield
    app.dependency_overrides[get_current_user] = make_test_user()


@pytest.fixture(autouse=True)
async def _seeded_devices(client):
    """The literal `Device/<id>`s this suite references are real rows."""
    await seed_devices(client)
