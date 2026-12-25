"""The Kumaran lab definitions (data/Kumaran/definitions) and the script that seeds them.

Runs the real seed code against the real routers on an in-memory database, with the base R4 validator on, so a
file the server would refuse (or a reference that does not resolve) fails here and not on the clinic's server.
"""

import importlib.util
from pathlib import Path

import pytest

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.main import app

_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "kumaran_definitions" / "seed.py"
_spec = importlib.util.spec_from_file_location("kumaran_seed", _SCRIPT)
seed = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(seed)


@pytest.fixture
def native_validation(monkeypatch):
    monkeypatch.setattr(settings.fhir_validation, "enabled", True)
    monkeypatch.setattr(settings.fhir_validation, "backend", "native")


def test_files_are_consistent():
    files = seed.load_files(seed.DEFAULT_DIR)
    assert seed.check_files(files) == []
    assert len(files["ActivityDefinition"]) == 50
    assert len(files["ChargeItemDefinition"]) == 50 + len(files["Medication"])  # a price for every test and every medicine
    assert len(files["Medication"]) >= 80

    # Strengths use only UCUM codes the server's validator knows ("mcg" is not one: UCUM writes "ug"). The native test
    # validator does not check UCUM, so this list is the guard; extend it only after checking https://ucum.org/ucum.
    valid = {"mg", "g", "ug", "mL", "L", "[IU]", "[USP'U]", "{tablet}", "{capsule}", "{vial}", "{sachet}", "{bag}"}
    used = {
        part["code"]
        for medication in files["Medication"]
        for ingredient in medication["ingredient"]
        for part in (ingredient["strength"]["numerator"], ingredient["strength"]["denominator"])
    }
    assert used <= valid, f"not valid UCUM codes: {sorted(used - valid)}"


async def test_seed_creates_everything_then_changes_nothing(client, native_validation):
    app.dependency_overrides[get_current_user] = seed.acting_as("org-test")
    files = seed.load_files(seed.DEFAULT_DIR)

    first = await seed.seed(client, files, say=lambda *_: None)
    assert {kind: c["created"] for kind, c in first.items()} == {
        "ObservationDefinition": len(files["ObservationDefinition"]),
        "SpecimenDefinition": len(files["SpecimenDefinition"]),
        "ActivityDefinition": len(files["ActivityDefinition"]),
        "ChargeItemDefinition": len(files["ChargeItemDefinition"]),
        "Medication": len(files["Medication"]),
    }

    # The links were rewritten to the server's own ids, and they resolve.
    lft = next(
        e["resource"]
        for e in (await client.get(f"{seed.API}/activity-definitions/", params={"_count": 100})).json()["entry"]
        if seed.identifier_of(e["resource"]) == "test-liver-function-test"
    )
    spec_id = lft["specimenRequirement"][0]["reference"].split("/")[1]
    assert spec_id.isdigit()
    assert (await client.get(f"{seed.API}/specimen-definitions/{spec_id}")).status_code == 200
    assert len(lft["observationResultRequirement"]) == 7

    # Each price points at its test through `instance` (R5), with the server's id, and is found by that link.
    activity_id = str(lft["id"])
    found = (await client.get(f"{seed.API}/charge-item-definitions/", params={"instance": f"ActivityDefinition/{activity_id}"})).json()
    charges = [e["resource"] for e in found["entry"]]
    assert len(charges) == 1
    assert charges[0]["instance"][0]["reference"] == f"ActivityDefinition/{activity_id}"
    assert charges[0]["propertyGroup"][0]["priceComponent"][0]["amount"] == {"value": 600, "currency": "INR"}

    # The medicines are saved with their code, form and strength.
    medications = [
        e["resource"]
        for e in (await client.get(f"{seed.API}/medications/", params={"_count": 200})).json()["entry"]
    ]
    assert len(medications) == len(files["Medication"])
    pantoprazole = next(m for m in medications if seed.identifier_of(m) == "pantoprazole-40-tablet")
    assert pantoprazole["code"]["coding"][0]["code"] == "314200"
    assert pantoprazole["ingredient"][0]["strength"]["numerator"] == {"value": 40, "unit": "mg", "system": "http://unitsofmeasure.org", "code": "mg"}

    # A medicine's price points at the Medication the same way, and says what one price covers.
    medication_id = str(pantoprazole["id"])
    found = (await client.get(f"{seed.API}/charge-item-definitions/", params={"instance": f"Medication/{medication_id}"})).json()
    charges = [e["resource"] for e in found["entry"]]
    assert len(charges) == 1
    component = charges[0]["propertyGroup"][0]["priceComponent"][0]
    assert component["amount"] == {"value": 8, "currency": "INR"}
    assert component["code"]["text"] == "Price per tablet"

    # A second run finds everything there and writes nothing.
    second = await seed.seed(client, files, say=lambda *_: None)
    assert all(c["created"] == 0 and c["updated"] == 0 for c in second.values())

    # --update brings existing records up to date without making duplicates.
    third = await seed.seed(client, files, update=True, say=lambda *_: None)
    assert all(c["created"] == 0 and c["kept"] == 0 for c in third.values())
