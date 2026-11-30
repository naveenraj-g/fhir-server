"""Real Media for the tests of the resources that point at one.

`DiagnosticReport.media.link`, `ClinicalImpression.investigation.item` and
`MedicationKnowledge.monograph.source` are existence-checked against the Media table. Those
suites refer to a Media by its literal public id (`Media/760000`); each integration test runs on
its own empty database and the Media public-id sequence starts at 760000, so creating one first
makes exactly that id real. (The suite simulates sequences with a process-wide counter in
tests/conftest.py, so the helper resets the Media counter first - safe because every test has a
fresh database.) A test that needs a Media that does *not* exist uses `Media/999999`.
"""

MEDIA_URL = "/api/fhir/v1/media/"
SEEDED_ID = 760000


async def seed_media(client) -> int:
    """Create one Media (public id 760000 on a fresh database) and return its id. Needs
    `media:create` on the current test user."""
    from tests.conftest import _seq_counters

    _seq_counters.pop("media_pub_seq", None)
    resp = await client.post(
        MEDIA_URL, json={"status": "completed", "content": {"title": "Seeded"}}
    )
    assert resp.status_code == 201, resp.text
    media = int(resp.json()["id"])
    assert media == SEEDED_ID, media
    return media
