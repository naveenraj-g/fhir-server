"""The query a notification sender runs: the Communications waiting to be sent, each with its recipient
Patient in the same answer (`_include=Communication:recipient`), narrowed to one patient or one channel.

The booking screen creates one Communication per channel (email, WhatsApp) with status `preparation`; the
sender reads them with their Patient, picks the address from the Patient's `telecom` and sends."""

import pytest

from tests.integration.communication.support import (
    BASE,
    communication_body,
    concept,
    create_communication,
    create_patient,
)

CHANNEL = "https://hms.drgodly.com/fhir/CodeSystem/notice-channel"


def _notice(patient_id: int, channel: str, status: str = "preparation") -> dict:
    return communication_body(
        resourceType="Communication",
        status=status,
        medium=[concept(CHANNEL, channel)],
        subject={"reference": f"Patient/{patient_id}"},
        recipient=[{"reference": f"Patient/{patient_id}"}],
        payload=[{"contentString": "Your appointment is booked."}],
    )


def _by_mode(bundle: dict, rtype: str, mode: str) -> set[str]:
    return {
        e["resource"]["id"]
        for e in bundle.get("entry") or []
        if e["resource"]["resourceType"] == rtype and e["search"]["mode"] == mode
    }


async def _search(client, **params) -> dict:
    resp = await client.get(BASE + "/", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.fixture
async def notices(client):
    """Patient A has an email and a WhatsApp notice waiting and an old completed one; patient B has an
    email notice waiting."""
    pa = await create_patient(client)
    pb = await create_patient(client)
    return {
        "pa": pa,
        "pb": pb,
        "a_email": await create_communication(client, _notice(pa, "email")),
        "a_whatsapp": await create_communication(client, _notice(pa, "whatsapp")),
        "a_done": await create_communication(client, _notice(pa, "email", "completed")),
        "b_email": await create_communication(client, _notice(pb, "email")),
    }


async def test_waiting_notices_come_with_their_patients_in_one_answer(client, notices):
    bundle = await _search(client, status="preparation", _include="Communication:recipient")
    matched = _by_mode(bundle, "Communication", "match")
    assert matched == {str(notices[k]) for k in ("a_email", "a_whatsapp", "b_email")}
    assert _by_mode(bundle, "Patient", "include") == {str(notices["pa"]), str(notices["pb"])}


async def test_narrowed_to_one_patient_only_that_patient_comes_back(client, notices):
    bundle = await _search(
        client,
        status="preparation",
        patient=f"Patient/{notices['pa']}",
        _include="Communication:recipient",
    )
    assert _by_mode(bundle, "Communication", "match") == {
        str(notices["a_email"]),
        str(notices["a_whatsapp"]),
    }
    assert _by_mode(bundle, "Patient", "include") == {str(notices["pa"])}


async def test_a_bare_patient_id_and_the_recipient_filter_work_too(client, notices):
    by_id = await _search(client, status="preparation", patient=str(notices["pb"]))
    assert _by_mode(by_id, "Communication", "match") == {str(notices["b_email"])}
    by_recipient = await _search(
        client,
        status="preparation",
        recipient=f"Patient/{notices['pb']}",
        _include="Communication:recipient",
    )
    assert _by_mode(by_recipient, "Communication", "match") == {str(notices["b_email"])}
    assert _by_mode(by_recipient, "Patient", "include") == {str(notices["pb"])}


async def test_one_channel_at_a_time(client, notices):
    bundle = await _search(
        client, status="preparation", medium=f"{CHANNEL}|whatsapp", _include="Communication:recipient"
    )
    assert _by_mode(bundle, "Communication", "match") == {str(notices["a_whatsapp"])}
    assert _by_mode(bundle, "Patient", "include") == {str(notices["pa"])}


async def test_a_notice_leaves_the_waiting_list_when_it_is_completed(client, notices):
    resp = await client.patch(
        f"{BASE}/{notices['a_email']}", json={"status": "completed"},
        headers={"Content-Type": "application/merge-patch+json"},
    )
    assert resp.status_code == 200, resp.text
    bundle = await _search(client, status="preparation", patient=f"Patient/{notices['pa']}")
    assert _by_mode(bundle, "Communication", "match") == {str(notices["a_whatsapp"])}
