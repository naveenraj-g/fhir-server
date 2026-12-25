"""Build the Kumaran medicine files from the formulary sheet.

Input   data/Kumaran/medications/formulary.csv   (edit this in Excel: one row per medicine)
Output  data/Kumaran/ValueSet-kumaran-medications.json            the doctor's medicine list (ValueSet, with names and brands)
        data/Kumaran/definitions/medications/med-<id>.json        one Medication resource per row (what it is: code, form, strength)
        data/Kumaran/definitions/charge-item-definitions/charge-med-<id>.json   one ChargeItemDefinition per medicine (its price per tablet, vial ...),
                                                                  from data/Kumaran/medications/prices.csv; `instance` points at the Medication
        data/Kumaran/medications/picker.json                      what the doctor's picker needs per code: the clinic's name, the brands, the group
                                                                  (copy it to hms-console/src/modules/shared/config/medications.json, or pass --console <file>)

Every code is looked up in the terminology database (RxNorm first, SNOMED CT second), never typed by hand, exactly like the
LOINC codes of the tests. The first run writes the code it found into the sheet (columns code_system, code, code_display) so
later runs need no database and a reviewer can see and change every match. A row that has a code already is not looked up again.
A row that finds no code is listed and left out of both outputs; the doctor can still type such a medicine as free text.

Run from the fhir-server folder (needs the terminology database for rows without a code):
  uv run python scripts/kumaran_medications/build.py                 # build, resolving missing codes
  uv run python scripts/kumaran_medications/build.py --write-codes   # also write the codes found into the sheet
  uv run python scripts/kumaran_medications/build.py --offline       # only rows that already have a code
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

SHEET = ROOT / "data" / "Kumaran" / "medications" / "formulary.csv"
VALUE_SET_FILE = ROOT / "data" / "Kumaran" / "ValueSet-kumaran-medications.json"
PICKER_FILE = ROOT / "data" / "Kumaran" / "medications" / "picker.json"
PRICES = ROOT / "data" / "Kumaran" / "medications" / "prices.csv"
CHARGE_DIR = ROOT / "data" / "Kumaran" / "definitions" / "charge-item-definitions"
CHARGE_PREFIX = "charge-med-"  # the tests' prices are charge-<test>.json in the same folder: only ours are rewritten
CHARGE_ID_SYSTEM = "https://hms.drgodly.com/fhir/identifier/charge-definition"
PRICE_DATE = "2026-12-25"
PUBLISHER = "Kumaran Gastro and Liver Care Center"
MEDICATION_DIR = ROOT / "data" / "Kumaran" / "definitions" / "medications"

BASE = "https://hms.drgodly.com/fhir"
ID_SYSTEM = f"{BASE}/identifier/medication-catalogue"
VALUE_SET_URL = f"{BASE}/ValueSet/kumaran-medications"
SYSTEMS = {
    "RxNorm": ("http://www.nlm.nih.gov/research/umls/rxnorm", "RxNorm"),
    "SNOMED_CT": ("http://snomed.info/sct", "SNOMED_CT"),
}
UCUM = "http://unitsofmeasure.org"
SYNONYM_USE = {"system": "http://snomed.info/sct", "code": "900000000000013009", "display": "Synonym"}
DEFINITION_USE = {"system": "http://snomed.info/sct", "code": "900000000000550004", "display": "Definition"}
COLUMNS = ["id", "ingredients", "form", "route", "atc", "group", "class", "use", "brands", "us_name", "code_system", "code", "code_display"]

# our form words -> what RxNorm calls it (best first)
RX_FORMS = {
    "tablet": ["Oral Tablet"],
    "delayed-release tablet": ["Delayed Release Oral Tablet"],
    "capsule": ["Oral Capsule"],
    "delayed-release capsule": ["Delayed Release Oral Capsule"],
    "extended-release capsule": ["Extended Release Oral Capsule", "24 HR Extended Release Oral Capsule"],
    "oral solution": ["Oral Solution"],
    "injection": ["Injection", "Injectable Solution"],
    "powder": ["Oral Powder", "Powder for Oral Solution"],
    "powder for oral solution": ["Powder for Oral Solution", "Oral Powder"],
    "granules for oral solution": ["Granules for Oral Solution", "Oral Granules"],
    "tablet for suspension": ["Tablet for Oral Suspension", "Oral Tablet"],
    "infusion": ["Injectable Solution", "Intravenous Solution"],
}
# SNOMED words for the dose form
SCT_FORMS = {
    "tablet": ["oral tablet"], "delayed-release tablet": ["gastro-resistant oral tablet", "oral tablet"],
    "capsule": ["oral capsule"], "delayed-release capsule": ["gastro-resistant oral capsule", "oral capsule"],
    "extended-release capsule": ["prolonged-release oral capsule", "modified-release oral capsule"],
    "oral solution": ["oral solution"], "injection": ["solution for injection", "powder for solution for injection", "injection"],
}
FORM_NICE = {
    "delayed-release tablet": "tablet (delayed release)", "delayed-release capsule": "capsule (delayed release)",
    "extended-release capsule": "capsule (extended release)", "powder for oral solution": "powder for drinking",
    "granules for oral solution": "granules for drinking", "tablet for suspension": "dispersible tablet",
}
PER_UNIT = {  # what one dose is, for the denominator of a strength given as plain "40 mg"
    "tablet": "{tablet}", "capsule": "{capsule}", "injection": "{vial}", "powder": "{sachet}", "granules": "{sachet}",
    "infusion": "{bag}",
}
MASS_MG = {"g": 1000.0, "gm": 1000.0, "mg": 1.0, "ug": 0.001, "mcg": 0.001}

# The unit a person writes in the sheet -> (UCUM code, text shown). UCUM spells micrograms "ug" and international units "[IU]":
# "mcg" is not a UCUM code, and the FHIR server's validator refuses the whole Medication for it.
UCUM_UNITS = {
    "mg": ("mg", "mg"), "g": ("g", "g"), "gm": ("g", "g"), "ug": ("ug", "mcg"), "mcg": ("ug", "mcg"),
    "ml": ("mL", "mL"), "l": ("L", "L"), "[iu]": ("[IU]", "IU"), "iu": ("[IU]", "IU"), "[usp'u]": ("[USP'U]", "USP unit"),
}


def ucum(unit: str) -> tuple[str, str]:
    """(code, text) for a unit written in the sheet; stops the build for a unit that is not known to be valid UCUM."""
    try:
        return UCUM_UNITS[unit.lower()]
    except KeyError:
        raise SystemExit(f"The unit '{unit}' is not one the build knows as UCUM. Add it to UCUM_UNITS (code and text) after checking https://ucum.org/ucum") from None


# ── the sheet ─────────────────────────────────────────────────────────────────────────────────────────────────────────


def read_sheet() -> list[dict]:
    with open(SHEET, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        for column in COLUMNS:
            row.setdefault(column, "")
            row[column] = (row[column] or "").strip()
    return rows


def write_sheet(rows: list[dict]) -> None:
    with open(SHEET, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


_STRENGTH = re.compile(r"^(?P<name>.+?)\s+(?P<value>[\d.]+)\s*(?P<unit>\[[^\]]+\]|[A-Za-z]+)(?:\s*/\s*(?P<per>[\d.]*)\s*(?P<per_unit>[A-Za-z]+))?$")


def parse_ingredients(text: str) -> list[dict]:
    """'pantoprazole 40 mg; domperidone 30 mg' or 'lactulose 10 g/15 mL' -> [{name, value, unit, per, per_unit}]"""
    out = []
    for part in [p.strip() for p in text.split(";") if p.strip()]:
        match = _STRENGTH.match(part)
        if not match:
            raise ValueError(f"cannot read the strength in '{part}'")
        out.append({
            "name": match["name"].strip(),
            "value": float(match["value"]),
            "unit": match["unit"],
            "per": float(match["per"]) if match["per"] else None,
            "per_unit": match["per_unit"],
        })
    return out


def number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else value


def friendly_name(row: dict) -> str:
    ingredients = parse_ingredients(row["ingredients"])
    parts = []
    for item in ingredients:
        name = item["name"][:1].upper() + item["name"][1:]
        strength = f"{number(item['value'])} {item['unit']}"
        if item["per_unit"]:
            strength += f"/{number(item['per']) if item['per'] else ''}{' ' if item['per'] else ''}{item['per_unit']}"
        parts.append(f"{name} {strength}")
    return f"{' + '.join(parts)} {FORM_NICE.get(row['form'], row['form'])}"


# ── finding the code ──────────────────────────────────────────────────────────────────────────────────────────────────


def mg_per_ml(item: dict) -> float | None:
    """Concentration in mg per mL, or None when the strength is not a mass per volume."""
    factor = MASS_MG.get(item["unit"].lower())
    if factor is None or not item["per_unit"] or item["per_unit"].lower() != "ml":
        return None
    return item["value"] * factor / (item["per"] or 1.0)


def rx_strengths(display: str) -> list[tuple[float, str, float | None, str | None]]:
    """'amoxicillin 500 MG / clavulanate 125 MG Oral Tablet' -> [(500, 'mg', None, None), (125, 'mg', None, None)]"""
    found = []
    for match in re.finditer(r"(?P<v>\d+(?:\.\d+)?)\s*(?P<u>MG|MCG|GM|UNT|ML|MEQ|\[[^\]]+\])(?:\s*(?:/|per)\s*(?P<pv>\d+(?:\.\d+)?)?\s*(?P<pu>ML|MG|HR))?", display, re.IGNORECASE):
        found.append((float(match["v"]), match["u"].lower(), float(match["pv"]) if match["pv"] else None, (match["pu"] or "").lower() or None))
    return found


def rx_matches(row: dict, ingredients: list[dict], display: str) -> bool:
    low = display.lower()
    if "[" in display.split(" Oral")[0] and "[" in display and re.search(r"\[[A-Za-z]", display):
        return False  # a brand (SBD), not the generic clinical drug
    names = [(row["us_name"] if row["us_name"] and len(ingredients) == 1 else item["name"]).lower() for item in ingredients]
    if not all(name in low for name in names):
        return False
    segments = [s for s in re.split(r"\s/\s", re.split(r"\s(?:Oral|Delayed|Extended|Injectable|Injection|Powder|Granules|Tablet|Intravenous|Chewable|Disintegrating)", display)[0])]
    if len(segments) != len(ingredients):
        return False
    strengths = rx_strengths(display)
    for item in ingredients:
        wanted = mg_per_ml(item)
        ok = False
        for value, unit, per_value, per_unit in strengths:
            if wanted is not None:
                if per_unit == "ml" or unit == "ml":
                    base = value * MASS_MG.get(unit, 1.0) / (per_value or 1.0)
                    ok = ok or abs(base - wanted) <= 0.03 * wanted
            else:
                factor = MASS_MG.get(item["unit"].lower())
                if factor is not None and unit in ("mg", "mcg", "gm"):
                    ok = ok or abs(value * MASS_MG[unit] - item["value"] * factor) < 1e-6
                elif unit in ("unt", item["unit"].lower()) or (unit == "unt" and item["unit"].lower() in ("[iu]", "iu")):
                    ok = ok or abs(value - item["value"]) < 1e-6
        if not ok:
            return False
    return True


# how SNOMED CT spells an ingredient that RxNorm or our sheet spells differently
SCT_NAMES = {
    "cholecalciferol": "colecalciferol", "phytonadione": "phytomenadione", "psyllium husk": "ispaghula husk",
    "tocopherol": "alpha tocopherol acetate", "mesalazine": "mesalamine", "hyoscine butylbromide": "scopolamine butylbromide",
    "ursodeoxycholic acid": "ursodeoxycholic acid", "paracetamol": "acetaminophen",
}
IN_DOSE_FORM = {"oral": " in oral dose form", "intravenous": " in parenteral dose form", "subcutaneous": " in parenteral dose form"}


def sct_name(name: str) -> str:
    return SCT_NAMES.get(name.lower(), name.lower())


async def resolve_snomed(session, row: dict, ingredients: list[dict]) -> tuple[str, str, str] | None:
    """SNOMED CT: the exact strength and form when it exists, else the product with these ingredients (no strength)."""
    from sqlalchemy import text

    names = [sct_name(item["name"]) for item in ingredients]
    result = await session.execute(
        text("select c.code, c.display from terminology_concept c join terminology_code_system s on s.id = c.code_system_id "
             "where s.name = 'SNOMED_CT' and c.active and c.display like 'Product containing%' and lower(c.display) like :p order by length(c.display) limit 800"),
        {"p": f"%{names[0]}%"},
    )
    rows = result.all()

    # 1. "Product containing precisely <ingredient> <N> milligram/1 each <form>": every name, every number, the form
    for code, display in rows:
        low = display.lower()
        if not low.startswith("product containing precisely "):
            continue
        if not all(name in low for name in names) or low.count(" and ") != len(names) - 1:
            continue
        # the amount of each ingredient, in mg (units count as themselves): "ivermectin 12 milligram/1 each ..." -> 12.
        # The "/1 milliliter" or "/1 each" after it is the denominator, not a strength.
        amounts = [
            float(value) * {"milligram": 1.0, "microgram": 0.001, "gram": 1000.0, "unit": 1.0}[unit]
            for value, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(milligram|microgram|gram|unit)\b", low)
        ]
        wanted = [item["value"] * MASS_MG.get(item["unit"].lower(), 1.0) for item in ingredients]
        if not all(any(abs(have - want) < 1e-6 for have in amounts) for want in wanted):
            continue
        if any(phrase in low for phrase in SCT_FORMS.get(row["form"], [])):
            return "SNOMED_CT", code, display

    # 2. "Product containing <a> and <b> [in oral dose form]": the same ingredients, strength left to the Medication resource
    suffix = IN_DOSE_FORM.get(row["route"], "")
    plain: tuple[str, str] | None = None
    specific: tuple[str, str] | None = None
    for code, display in rows:
        low = display.lower()
        if not low.startswith("product containing ") or low.startswith(("product containing precisely ", "product containing only ")):
            continue
        body = low[len("product containing "):]
        form_specific = bool(suffix) and body.endswith(suffix)
        if " in " in body and not form_specific:
            continue
        body = body[: -len(suffix)] if form_specific else body
        parts = sorted(p.strip() for p in re.split(r",| and ", body) if p.strip())
        if parts == sorted(names):
            if form_specific:
                specific = specific or (code, display)
            else:
                plain = plain or (code, display)
    chosen = specific or plain
    return ("SNOMED_CT", *chosen) if chosen else None


async def resolve(session, row: dict) -> tuple[str, str, str] | None:
    from sqlalchemy import text

    ingredients = parse_ingredients(row["ingredients"])
    first = (row["us_name"] if row["us_name"] and len(ingredients) == 1 else ingredients[0]["name"]).lower()
    result = await session.execute(
        text("select c.code, c.display from terminology_concept c join terminology_code_system s on s.id = c.code_system_id "
             "where s.name = 'RxNorm' and c.active and lower(c.display) like :p order by length(c.display) limit 600"),
        {"p": f"%{first}%"},
    )
    candidates = [(code, display) for code, display in result.all() if rx_matches(row, ingredients, display)]
    for phrase in RX_FORMS.get(row["form"], []):
        for code, display in candidates:
            if display.lower().endswith(phrase.lower()):
                return "RxNorm", code, display
    return await resolve_snomed(session, row, ingredients)


async def find_codes(rows: list[dict]) -> None:
    from app.core.config import settings
    from app.core.database import Database

    database = Database(settings.FHIR_DATABASE_URL)
    try:
        async with database.session() as session:
            for row in rows:
                if row["code"]:
                    continue
                found = await resolve(session, row)
                if found:
                    row["code_system"], row["code"], row["code_display"] = found
    finally:
        await database.disconnect()


# ── the files ─────────────────────────────────────────────────────────────────────────────────────────────────────────


def sentence(row: dict) -> str:
    atc = f" (ATC {row['atc']})" if row["atc"] else ""
    return f"{row['class']}{atc}: {row['use']}"


def medication_resource(row: dict) -> dict:
    ingredients = parse_ingredients(row["ingredients"])
    kind = next((key for key in PER_UNIT if key in row["form"]), "tablet")
    system, _ = SYSTEMS[row["code_system"]]
    items = []
    for item in ingredients:
        code, shown = ucum(item["unit"])
        numerator = {"value": number(item["value"]), "unit": shown, "system": UCUM, "code": code}
        if item["per_unit"]:
            per_code, per_shown = ucum(item["per_unit"])
            denominator = {"value": number(item["per"] or 1), "unit": per_shown, "system": UCUM, "code": per_code}
        else:
            denominator = {"value": 1, "unit": kind.strip("{}"), "system": UCUM, "code": PER_UNIT[kind]}
        items.append({"itemCodeableConcept": {"text": item["name"][:1].upper() + item["name"][1:]}, "isActive": True, "strength": {"numerator": numerator, "denominator": denominator}})
    return {
        "resourceType": "Medication",
        "identifier": [{"system": ID_SYSTEM, "value": row["id"]}],
        "code": {"coding": [{"system": system, "code": row["code"], "display": row["code_display"]}], "text": friendly_name(row)},
        "status": "active",
        "form": {"text": FORM_NICE.get(row["form"], row["form"])},
        "ingredient": items,
    }


def read_prices() -> dict[str, float]:
    with open(PRICES, encoding="utf-8-sig", newline="") as handle:
        return {row["id"].strip(): float(row["price_inr"]) for row in csv.DictReader(handle) if row["id"].strip()}


def sold_per(row: dict) -> str:
    """What one price covers: the smallest thing a pharmacy hands over (one tablet, one vial ...), from the form."""
    form = row["form"]
    for word, unit in (("tablet", "tablet"), ("capsule", "capsule"), ("injection", "vial"), ("infusion", "bag"), ("powder", "sachet"), ("granules", "sachet"), ("solution", "bottle")):
        if word in form:
            return unit
    raise SystemExit(f"{row['id']}: no unit to price the form '{form}' per. Add it to sold_per().")


def charge_resource(row: dict, price: float) -> dict:
    """The price of one medicine (FHIR R5 ChargeItemDefinition; `instance` is the Medication, found by its identifier at seed time)."""
    system, _ = SYSTEMS[row["code_system"]]
    name = friendly_name(row)
    unit = sold_per(row)
    return {
        "resourceType": "ChargeItemDefinition",
        "url": f"{BASE}/ChargeItemDefinition/{CHARGE_PREFIX}{row['id']}",
        "identifier": [
            {"system": CHARGE_ID_SYSTEM, "value": f"{CHARGE_PREFIX}{row['id']}"},
            {"system": system, "value": row["code"]},
        ],
        "version": "1.0.0",
        "name": "Charge" + "".join(part.capitalize() for part in re.split(r"[^A-Za-z0-9]+", row["id"]) if part) + "Medicine",
        "title": f"{name}: charge",
        "status": "active",
        "experimental": False,
        "date": PRICE_DATE,
        "publisher": PUBLISHER,
        "description": f"What the clinic charges for one {unit} of {name}. DRAFT price in Indian rupees, typical of Indian pharmacies; the clinic replaces it with its own rate.",
        "jurisdiction": [{"coding": [{"system": "urn:iso:std:iso:3166", "code": "IN", "display": "India"}]}],
        "code": {"coding": [{"system": system, "code": row["code"], "display": row["code_display"]}], "text": name},
        "instance": [{"reference": f"Medication/{row['id']}", "display": name}],
        "applicability": [{"effectivePeriod": {"start": PRICE_DATE}}],
        "propertyGroup": [{"priceComponent": [{"type": "base", "code": {"text": f"Price per {unit}"}, "amount": {"value": number(price), "currency": "INR"}}]}],
    }


def designation(use: dict, value: str) -> dict:
    return {"language": "en", "use": use, "value": value}


def value_set(rows: list[dict]) -> dict:
    by_system: dict[str, list[dict]] = {}
    for row in rows:
        system, _ = SYSTEMS[row["code_system"]]
        names = [friendly_name(row)] + [b.strip() for b in row["brands"].split(";") if b.strip()]
        if row["us_name"] and row["us_name"].lower() not in friendly_name(row).lower():
            names.append(friendly_name(row).replace(parse_ingredients(row["ingredients"])[0]["name"].capitalize(), row["us_name"].capitalize(), 1))
        seen: set[str] = set()
        unique = [n for n in names if not (n.lower() in seen or seen.add(n.lower()))]
        by_system.setdefault(system, []).append({
            "code": row["code"],
            "display": row["code_display"],
            "designation": [designation(SYNONYM_USE, n) for n in unique] + [designation(DEFINITION_USE, sentence(row))],
        })
    return {
        "resourceType": "ValueSet",
        "id": "kumaran-medications",
        "url": VALUE_SET_URL,
        "version": "0.1.0",
        "name": "KumaranMedications",
        "title": "Kumaran medicines",
        "status": "draft",
        "publisher": "Kumaran Gastro and Liver Care Center",
        "description": "Medicines the doctor can prescribe (MedicationRequest.medication). A starting list drafted for a gastro and liver clinic, NOT confirmed by the clinic: a doctor and a pharmacist must correct it. Brand names are Indian brands given as synonyms.",
        "compose": {"include": [{"system": system, "concept": concepts} for system, concepts in by_system.items()]},
    }


SHORT_SYSTEM = {"RxNorm": "rxnorm", "SNOMED_CT": "sct"}


def group_id(name: str) -> str:
    """'Acid and stomach' -> 'acidAndStomach' (a key of the picker's translated group headings)."""
    words = re.findall(r"[A-Za-z0-9]+", name)
    return words[0].lower() + "".join(w.capitalize() for w in words[1:]) if words else "other"


def picker_config(rows: list[dict]) -> dict:
    """What the console's picker needs besides the value set. The clinic's name and the brands are NOT taken from the
    terminology service's synonyms: a SNOMED CT concept arrives with SNOMED's own synonyms, stored before ours, so the clinic's
    own name cannot be told apart there."""
    groups: dict[str, list[dict]] = {}
    for row in rows:
        brands = [b.strip() for b in row["brands"].split(";") if b.strip()]
        groups.setdefault(row["group"] or "Other", []).append({
            "system": SHORT_SYSTEM[row["code_system"]],
            "code": row["code"],
            "name": friendly_name(row),
            "brands": brands,
        })
    return {
        "valueSet": {"id": "kumaran-medications", "url": VALUE_SET_URL},
        "groups": [{"id": group_id(name), "codes": codes} for name, codes in groups.items()],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write-codes", action="store_true", help="write the codes found into the sheet")
    parser.add_argument("--offline", action="store_true", help="do not look codes up; use only rows that have one")
    parser.add_argument("--console", help="also write the picker config to this file (hms-console/src/modules/shared/config/medications.json)")
    args = parser.parse_args()

    rows = read_sheet()
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)):
        print("duplicate ids:", sorted({i for i in ids if ids.count(i) > 1}))
        return 1
    for row in rows:
        parse_ingredients(row["ingredients"])  # fails early with the row's text

    if not args.offline:
        asyncio.run(find_codes(rows))
    if args.write_codes:
        write_sheet(rows)

    coded = [row for row in rows if row["code"]]
    missing = [row for row in rows if not row["code"]]
    by_code: dict[tuple[str, str], list[str]] = {}
    for row in coded:
        by_code.setdefault((row["code_system"], row["code"]), []).append(row["id"])
    twice = {key: ids for key, ids in by_code.items() if len(ids) > 1}
    if twice:  # two rows with one code would be one concept in the value set: say so instead of hiding one
        for (system, code), ids in twice.items():
            print(f"the code {system} {code} is used by {', '.join(ids)}")
        return 1
    MEDICATION_DIR.mkdir(parents=True, exist_ok=True)
    for old in MEDICATION_DIR.glob("med-*.json"):
        old.unlink()
    for row in coded:
        (MEDICATION_DIR / f"med-{row['id']}.json").write_text(json.dumps(medication_resource(row), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    prices = read_prices()
    unpriced = [row["id"] for row in coded if row["id"] not in prices]
    unknown = sorted(set(prices) - {row["id"] for row in rows})
    if unpriced or unknown:
        print("prices.csv is out of step with the sheet:")
        for text in unpriced:
            print(f"  no price for {text}")
        for text in unknown:
            print(f"  a price for {text}, which is not in the sheet")
        return 1
    CHARGE_DIR.mkdir(parents=True, exist_ok=True)
    for old in CHARGE_DIR.glob(f"{CHARGE_PREFIX}*.json"):
        old.unlink()
    for row in coded:
        (CHARGE_DIR / f"{CHARGE_PREFIX}{row['id']}.json").write_text(json.dumps(charge_resource(row, prices[row["id"]]), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    VALUE_SET_FILE.write_text(json.dumps(value_set(coded), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    picker = json.dumps(picker_config(coded), indent=2, ensure_ascii=False) + "\n"
    PICKER_FILE.write_text(picker, encoding="utf-8")
    if args.console:
        Path(args.console).write_text(picker, encoding="utf-8")

    print(f"{len(coded)} prices written.")
    print(f"{len(coded)} of {len(rows)} medicines have a code and were written ({sum(r['code_system'] == 'RxNorm' for r in coded)} RxNorm, {sum(r['code_system'] == 'SNOMED_CT' for r in coded)} SNOMED CT).")
    if missing:
        print(f"{len(missing)} have no code yet and are left out:")
        for row in missing:
            print(f"  - {row['id']}  ({row['ingredients']}, {row['form']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
