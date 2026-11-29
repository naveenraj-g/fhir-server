import pytest

from app.auth.dependencies import get_current_user
from app.main import app
from tests.conftest import make_test_user
from tests.helpers.substances import seed_substances

# The specimen definition's own scopes, plus the ones the tests need to create the resources
# around it (the organization that assigns an identifier, and the activity definition that can
# name it).
SPECIMEN_DEFINITION_PERMS = [
    "specimen_definition:create",
    "specimen_definition:read",
    "specimen_definition:update",
    "specimen_definition:delete",
    "organization:create",
    "organization:read",
    "activity_definition:create",
    "activity_definition:read",
    "detected_issue:create",
    "detected_issue:read",
]


@pytest.fixture(autouse=True)
def _set_permissions(client):
    app.dependency_overrides[get_current_user] = make_test_user(
        permissions=SPECIMEN_DEFINITION_PERMS
    )
    yield
    app.dependency_overrides[get_current_user] = make_test_user()


@pytest.fixture(autouse=True)
async def _seeded_substances(client):
    """The literal `Substance/<id>`s this suite references are real rows."""
    await seed_substances(client)
