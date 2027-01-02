"""Build the Kumaran laboratory catalogue files from data/Kumaran/client-data/laboratory/catalogue.psv.

The sheet is the only file anyone edits. This script writes everything under data/Kumaran/client-data/laboratory/generated/
(it deletes that folder first, so never edit a generated file by hand):

  definitions/observation-definitions/   one per result field (one per test, plus the extra "Result fields" rows)
  definitions/specimen-definitions/      one per kind of sample (the 7 the clinic already has, copied, and the new ones)
  definitions/activity-definitions/      one per orderable test or profile
  definitions/charge-item-definitions/   one price per orderable test or profile (FHIR R5; a price of 0 is kept)
  valuesets/ValueSet-kumaran-lab-*.json  one per section, and `kumaran-lab-tests` with every test (LOINC codes, the
                                         clinic's own name as a synonym)

The definitions folder has the same layout as data/Kumaran/definitions, so the existing seeder loads it:

  just kumaran-lab-build
  uv run python scripts/kumaran_definitions/seed.py --dir data/Kumaran/client-data/laboratory/generated/definitions --dry-run

Columns of the sheet (separator |):
  section   heading on the clinic's screen (becomes the ActivityDefinition topic and one value set)
  name      the clinic's own wording
  price     rupees; empty for a "Result fields" row (no price: not orderable on its own)
  sample    serum, edta, fluoride, citrate, heparin, urine, urine24, stool, fluid, sputum, swab, pus, semen, tissue,
            culture, none
  loinc     LOINC code (http://loinc.org). Every test and result field uses one; it is checked against
            terminology_data/LoincTableCore.csv (must exist and be ACTIVE) and the display is LOINC's own long name.
            A row with no code is NOT written (not mapped yet, or a duplicate of a test that has the code); the run
            lists them. Two written rows may not share a code.
  type      N number (unit, low, high), Q positive/negative style result, T free text, F a result field that is
            not orderable (no ActivityDefinition, no price), P profile (its results are its members' results)
  unit      UCUM code of a number
  low,high  adult reference range (typical values, the clinic replaces them)
  members   for a profile: the names (; separated) of the rows whose results it reports
  note      anything worth knowing; not written to the files

The clinic's own wording is the title of a definition and the text of its code; the coding itself is LOINC.
An ActivityDefinition is found by its LOINC identifier (http://loinc.org|code), as the console and the laboratory expect.
"""

from __future__ import annotations

import csv
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "data" / "Kumaran" / "client-data" / "laboratory"
SHEET = LAB / "catalogue.psv"
OUT = LAB / "generated"
EXISTING_SPECIMENS = ROOT / "data" / "Kumaran" / "definitions" / "specimen-definitions"

BASE = "https://hms.drgodly.com/fhir"
ID_SYSTEM = f"{BASE}/identifier/lab-definition"
CHARGE_ID_SYSTEM = f"{BASE}/identifier/charge-definition"
LOINC = "http://loinc.org"
LOINC_TABLE = ROOT / "terminology_data" / "LoincTableCore.csv"
EXISTING_ACTIVITIES = ROOT / "data" / "Kumaran" / "definitions" / "activity-definitions"
PUBLISHER = "Kumaran Gastro and Liver Care Center"
DATE = "2026-12-29"
UCUM = "http://unitsofmeasure.org"

COLUMNS = ["section", "name", "price", "sample", "type", "loinc", "unit", "low", "high", "members", "note"]

# sample column -> SpecimenDefinition identifier. The first seven already exist (copied from definitions/).
SAMPLES = {
    "serum": "spec-serum",
    "edta": "spec-edta-blood",
    "fluoride": "spec-fluoride-plasma",
    "citrate": "spec-citrate-plasma",
    "urine": "spec-urine",
    "stool": "spec-stool",
    "tissue": "spec-tissue-formalin",
    "heparin": "spec-heparin-blood",
    "urine24": "spec-urine-24h",
    "fluid": "spec-body-fluid",
    "sputum": "spec-sputum",
    "swab": "spec-swab",
    "pus": "spec-pus",
    "semen": "spec-semen",
    "culture": "spec-blood-culture",
}

# New kinds of sample: name, how it is taken, container, minimum volume (mL, or None), what to refuse, how to keep it.
NEW_SPECIMENS = {
    "spec-heparin-blood": ("Heparinised whole blood (blood gas, ionised calcium)", "Arterial or venous blood into a heparinised syringe or tube, no air bubbles.", "Heparin syringe or green cap tube", 1, ["Air bubbles", "Clotted sample", "Sample older than 30 minutes"], "Keep sealed and on ice. Run within 30 minutes."),
    "spec-urine-24h": ("Urine, 24 hours", "All urine for 24 hours: discard the first morning sample, then collect every passing for 24 hours, including the next morning's first.", "24 hour urine container", None, ["Incomplete collection", "Wrong start time written"], "Keep the container cool during the collection. Measure the total volume."),
    "spec-body-fluid": ("Body fluid (ascitic, pleural, other)", "Fluid taken by the doctor by aspiration (tap) in a sterile way.", "Sterile container; a plain tube and an EDTA tube for the count", 2, ["Leaking container", "Not labelled with the kind of fluid"], "Send at once. Room temperature."),
    "spec-sputum": ("Sputum", "A deep cough sample, first morning if possible, after rinsing the mouth with water. Not saliva.", "Sterile wide-mouth sputum container", 2, ["Saliva only", "Leaking container"], "Room temperature. Send within 2 hours."),
    "spec-swab": ("Swab (nose, throat or other)", "Swab taken by trained staff from the site named on the request.", "Sterile swab in transport medium", None, ["Dry swab with no medium", "Not labelled with the site"], "Keep cool (2 to 8 degrees C). Send within 24 hours."),
    "spec-pus": ("Pus or wound discharge", "Pus or discharge taken from the site with a sterile swab or syringe before any antibiotic is applied.", "Sterile swab in transport medium or sterile container", None, ["Dry swab with no medium", "Not labelled with the site"], "Room temperature. Send within 2 hours."),
    "spec-semen": ("Semen", "After 2 to 7 days without ejaculation, collected by masturbation into the container, the whole sample.", "Sterile wide-mouth container", None, ["Incomplete sample", "Sample older than 1 hour"], "Keep at body temperature. Bring to the lab within 1 hour."),
    "spec-blood-culture": ("Blood for culture", "Venipuncture after cleaning the skin with an antiseptic, blood straight into the culture bottles (aerobic and anaerobic).", "Blood culture bottles", 8, ["Contaminated bottle", "Wrong bottle volume"], "Room temperature. Do not refrigerate. Send at once."),
}

USAGE = {
    "Fasting Blood Sugar (FBS)": "Fasting for 8 hours. Water is allowed.",
    "Insulin (Fasting)": "Fasting for 8 hours. Water is allowed.",
    "Lipid Profile": "Fasting for 9 to 12 hours. No alcohol for 24 hours.",
    "Glucose Tolerance Test (GTT)": "Fasting overnight. Follow the lab's own instructions for the glucose drink and the timed samples.",
    "Glucose Challenge Test": "No fasting is needed. Follow the lab's own instructions.",
    "Diabetic Profile": "Fasting sample first, then one 2 hours after a meal.",
    "24 Hours Urine Microalbuminuria": "Collect all urine for 24 hours (see the sample instructions).",
    "Semen Analysis": "2 to 7 days without ejaculation before the sample.",
}

UNIT_CODES = {"mg/24h": "mg/(24.h)"}  # sheet unit -> UCUM code, when they differ
UNIT_SHOWN = {"mg/24h": "mg/24 h", "1": "ratio"}  # sheet unit -> what a person reads, when it differs


# ── Helpers ────────────────────────────────────────────────────────────────


def slug_of(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s


def pascal(name: str) -> str:
    return "".join(w[:1].upper() + w[1:] for w in re.split(r"[^A-Za-z0-9]+", name) if w)


def write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def quantity(value: float, unit: str) -> dict:
    code = UNIT_CODES.get(unit, unit)
    return {"value": value, "unit": UNIT_SHOWN.get(unit, unit), "system": UCUM, "code": code}


def number(text: str) -> float | int:
    v = float(text)
    return int(v) if v == int(v) else v


def load_loinc(codes: set[str]) -> dict[str, tuple[str, str]]:
    """code -> (status, LONG_COMMON_NAME) for the codes asked for, read from the terminology data."""
    found: dict[str, tuple[str, str]] = {}
    with LOINC_TABLE.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["LOINC_NUM"] in codes:
                found[row["LOINC_NUM"]] = (row["STATUS"], row["LONG_COMMON_NAME"])
    return found


LOINC_NAMES: dict[str, tuple[str, str]] = {}


def coding_of(r: dict) -> dict:
    """The LOINC coding of a row (code and LOINC's own name), with the clinic's wording as the text."""
    return {"coding": [{"system": LOINC, "code": r["loinc"], "display": LOINC_NAMES[r["loinc"]][1]}], "text": r["name"]}


# ── Sheet ──────────────────────────────────────────────────────────────────


def read_sheet() -> list[dict]:
    rows: list[dict] = []
    for number_, line in enumerate(SHEET.read_text(encoding="utf-8").splitlines(), 1):
        if number_ == 1 or not line.strip():
            continue
        parts = line.split("|")
        parts += [""] * (len(COLUMNS) - len(parts))
        if len(parts) > len(COLUMNS):
            raise SystemExit(f"catalogue.psv line {number_}: {len(parts)} columns (expected {len(COLUMNS)}): {line[:80]}")
        row = dict(zip(COLUMNS, (p.strip() for p in parts)))
        row["line"] = number_
        row["slug"] = slug_of(row["name"])
        rows.append(row)
    return rows


def check(rows: list[dict]) -> list[str]:
    problems: list[str] = []
    seen: dict[str, int] = {}
    names = {r["name"] for r in rows}
    for r in rows:
        where = f"line {r['line']} ({r['name']})"
        if r["slug"] in seen:
            problems.append(f"{where}: same id as line {seen[r['slug']]}")
        seen[r["slug"]] = r["line"]
        if r["loinc"] and not re.fullmatch(r"\d{1,7}-\d", r["loinc"]):
            problems.append(f"{where}: the loinc code looks wrong")
        if r["type"] not in ("N", "Q", "T", "F", "P"):
            problems.append(f"{where}: type must be N, Q, T, F or P")
        if r["sample"] and r["sample"] != "none" and r["sample"] not in SAMPLES:
            problems.append(f"{where}: unknown sample '{r['sample']}'")
        if r["type"] != "F" and not re.fullmatch(r"\d+(\.\d+)?", r["price"] or ""):
            problems.append(f"{where}: price must be a number")
        if r["type"] == "N" and not r["unit"]:
            problems.append(f"{where}: a number needs a unit")
        for field in ("low", "high"):
            if r[field] and not re.fullmatch(r"-?\d+(\.\d+)?", r[field]):
                problems.append(f"{where}: {field} is not a number")
        if r["type"] == "P":
            for member in filter(None, (m.strip() for m in r["members"].split(";"))):
                if member not in names:
                    problems.append(f"{where}: member '{member}' is not a row of the sheet")
            if not r["members"]:
                problems.append(f"{where}: a profile needs members")
    return problems


# ── Resources ──────────────────────────────────────────────────────────────


def observation_definition(r: dict) -> dict:
    out: dict = {
        "resourceType": "ObservationDefinition",
        "identifier": [{"system": ID_SYSTEM, "value": f"lobs-{r['slug']}"}],
        "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category", "code": "laboratory", "display": "Laboratory"}]}],
        "code": coding_of(r),
        "permittedDataType": [{"N": "Quantity", "Q": "CodeableConcept", "T": "string", "F": "Quantity"}[r["type"]]],
        "multipleResultsAllowed": False,
        "preferredReportName": r["name"],
    }
    if r["type"] in ("N", "F"):
        unit = r["unit"]
        coding = {"coding": [{"system": UCUM, "code": UNIT_CODES.get(unit, unit), "display": UNIT_SHOWN.get(unit, unit)}]}
        high = float(r["high"]) if r["high"] else 0
        out["quantitativeDetails"] = {
            "customaryUnit": coding,
            "unit": coding,
            "decimalPrecision": 2 if 0 < high < 1 else 1 if 0 < high < 100 else 0,
        }
        if r["low"] or r["high"]:
            span: dict = {}
            if r["low"]:
                span["low"] = quantity(number(r["low"]), unit)
            if r["high"]:
                span["high"] = quantity(number(r["high"]), unit)
            out["qualifiedInterval"] = [
                {"category": "reference", "range": span, "context": {"text": "Adult"}, "age": {"low": {"value": 18, "unit": "a", "system": UCUM, "code": "a"}}}
            ]
    return out


def specimen_definition(identifier: str) -> dict:
    title, how, container, minimum, reject, keep = NEW_SPECIMENS[identifier]
    typed: dict = {
        "isDerived": False,
        "type": {"text": title},
        "preference": "preferred",
        "container": {"type": {"text": container}},
        "rejectionCriterion": [{"text": t} for t in reject],
        "handling": [{"temperatureQualifier": {"text": "As written"}, "instruction": keep}],
    }
    if minimum:
        typed["container"]["minimumVolumeQuantity"] = {"value": minimum, "unit": "mL", "system": UCUM, "code": "mL"}
    return {
        "resourceType": "SpecimenDefinition",
        "identifier": {"system": ID_SYSTEM, "value": identifier},
        "typeCollected": {"text": title},
        "collection": [{"text": how}],
        "typeTested": [typed],
    }


def activity_definition(r: dict, results: list[str]) -> dict:
    out: dict = {
        "resourceType": "ActivityDefinition",
        "url": f"{BASE}/ActivityDefinition/lab-{r['slug']}",
        "identifier": [{"system": ID_SYSTEM, "value": f"lab-{r['slug']}"}, {"system": LOINC, "value": r["loinc"]}],
        "version": "1.0.0",
        "name": pascal(r["name"]),
        "title": r["name"],
        "status": "active",
        "experimental": False,
        "date": DATE,
        "publisher": PUBLISHER,
        "description": f"{r['name']} ({r['section']}), as the clinic lists it.",
        "jurisdiction": [{"coding": [{"system": "urn:iso:std:iso:3166", "code": "IN", "display": "India"}]}],
        "topic": [{"text": r["section"]}],
        "kind": "ServiceRequest",
        "code": coding_of(r),
        "intent": "order",
        "priority": "routine",
        "doNotPerform": False,
        "participant": [{"type": "practitioner", "role": {"text": "Laboratory technician"}}],
    }
    if r["name"] in USAGE:
        out["usage"] = USAGE[r["name"]]
    if r["sample"] and r["sample"] != "none":
        out["specimenRequirement"] = [{"reference": f"SpecimenDefinition/{SAMPLES[r['sample']]}", "display": NEW_SPECIMENS.get(SAMPLES[r["sample"]], (r["sample"],))[0]}]
    out["observationResultRequirement"] = [{"reference": f"ObservationDefinition/lobs-{slug}", "display": name} for slug, name in results]
    return out


def charge_item_definition(r: dict) -> dict:
    return {
        "resourceType": "ChargeItemDefinition",
        "url": f"{BASE}/ChargeItemDefinition/charge-lab-{r['slug']}",
        "identifier": [{"system": CHARGE_ID_SYSTEM, "value": f"charge-lab-{r['slug']}"}, {"system": LOINC, "value": r["loinc"]}],
        "version": "1.0.0",
        "name": f"{pascal(r['name'])}Charge",
        "title": f"{r['name']}: charge",
        "status": "active",
        "experimental": False,
        "date": DATE,
        "publisher": PUBLISHER,
        "description": f"What the clinic charges for {r['name']}, from the clinic's own price list. A price of 0 means the screen shows no charge.",
        "jurisdiction": [{"coding": [{"system": "urn:iso:std:iso:3166", "code": "IN", "display": "India"}]}],
        "code": coding_of(r),
        "instance": [{"reference": f"ActivityDefinition/lab-{r['slug']}", "display": r["name"]}],
        "applicability": [{"effectivePeriod": {"start": DATE}}],
        "propertyGroup": [{"priceComponent": [{"type": "base", "code": {"text": "Test charge"}, "amount": {"value": number(r["price"]), "currency": "INR"}}]}],
    }


def value_set(slug: str, title: str, description: str, rows: list[dict]) -> dict:
    return {
        "resourceType": "ValueSet",
        "id": f"kumaran-lab-{slug}",
        "url": f"{BASE}/ValueSet/kumaran-lab-{slug}",
        "version": "1.0.0",
        "name": f"KumaranLab{pascal(slug)}",
        "title": title,
        "status": "active",
        "publisher": PUBLISHER,
        "description": description,
        "compose": {
            "include": [
                {
                    "system": LOINC,
                    "concept": [
                        {
                            "code": r["loinc"],
                            "display": LOINC_NAMES[r["loinc"]][1],
                            "designation": [
                                {
                                    "language": "en",
                                    "use": {"system": "http://snomed.info/sct", "code": "900000000000013009", "display": "Synonym"},
                                    "value": r["name"],
                                }
                            ],
                        }
                        for r in rows
                    ],
                }
            ]
        },
    }


# ── Run ────────────────────────────────────────────────────────────────────


def main() -> None:
    all_rows = read_sheet()
    problems = check(all_rows)

    # Every written row has a LOINC code that exists and is ACTIVE; two rows may not share one.
    LOINC_NAMES.update(load_loinc({r["loinc"] for r in all_rows if r["loinc"]}))
    owner: dict[str, str] = {}
    for r in all_rows:
        if not r["loinc"]:
            continue
        where = f"line {r['line']} ({r['name']})"
        status = LOINC_NAMES.get(r["loinc"], (None, ""))[0]
        if status is None:
            problems.append(f"{where}: LOINC {r['loinc']} is not in {LOINC_TABLE.name}")
        elif status != "ACTIVE":
            problems.append(f"{where}: LOINC {r['loinc']} is {status}, not ACTIVE")
        if r["loinc"] in owner:
            problems.append(f"{where}: LOINC {r['loinc']} is already used by {owner[r['loinc']]}")
        owner[r["loinc"]] = r["name"]
    if problems:
        print("The sheet has problems:")
        for p in problems:
            print("  -", p)
        sys.exit(1)

    rows = [r for r in all_rows if r["loinc"]]
    skipped = [r for r in all_rows if not r["loinc"]]
    by_name = {r["name"]: r for r in all_rows}
    written = {r["name"] for r in rows}
    dropped_members: list[str] = []

    def results_of(r: dict) -> list[tuple[str, str]]:
        """(slug, name) of every result field a test reports: itself, or for a profile its members' (nested profiles flattened).
        A member with no LOINC code is not written, so it is left out (and listed at the end)."""
        if r["type"] != "P":
            return [(r["slug"], r["name"])]
        found: list[tuple[str, str]] = []
        for member in (m.strip() for m in r["members"].split(";") if m.strip()):
            target = by_name[member]
            if target["type"] != "P" and member not in written:
                dropped_members.append(f"{r['name']}: {member}")
                continue
            for item in results_of(target):
                if item not in found:
                    found.append(item)
        return found

    if OUT.exists():
        shutil.rmtree(OUT)
    defs = OUT / "definitions"

    for r in rows:
        if r["type"] != "P":
            write(defs / "observation-definitions" / f"lobs-{r['slug']}.json", observation_definition(r))

    orderable = [r for r in rows if r["type"] != "F"]
    used = {SAMPLES[r["sample"]] for r in orderable if r["sample"] and r["sample"] != "none"}
    for identifier in sorted(used):
        target = defs / "specimen-definitions" / f"{identifier}.json"
        if identifier in NEW_SPECIMENS:
            write(target, specimen_definition(identifier))
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(EXISTING_SPECIMENS / f"{identifier}.json", target)

    for r in orderable:
        write(defs / "activity-definitions" / f"lab-{r['slug']}.json", activity_definition(r, results_of(r)))
        write(defs / "charge-item-definitions" / f"charge-lab-{r['slug']}.json", charge_item_definition(r))

    sections: dict[str, list[dict]] = {}
    for r in orderable:
        sections.setdefault(r["section"], []).append(r)
    for section, items in sections.items():
        write(
            OUT / "valuesets" / f"ValueSet-kumaran-lab-{slug_of(section)}.json",
            value_set(slug_of(section), f"Kumaran laboratory: {section}", f"The clinic's {section} tests (LOINC codes).", items),
        )
    write(
        OUT / "valuesets" / "ValueSet-kumaran-lab-tests.json",
        value_set("tests", "Kumaran laboratory: all tests", "Every test of the clinic's laboratory price list (LOINC codes, the clinic's wording as a synonym). Bind ServiceRequest.code to this one.", orderable),
    )

    # LOINC codes the older set (data/Kumaran/definitions) already has: both sets would answer the same identifier.
    older: dict[str, str] = {}
    for path in sorted(EXISTING_ACTIVITIES.glob("*.json")):
        for ident in json.loads(path.read_text(encoding="utf-8")).get("identifier", []):
            if ident.get("system") == LOINC:
                older[ident["value"]] = path.stem
    overlap = [(r["name"], older[r["loinc"]]) for r in orderable if r["loinc"] in older]

    profiles = [r for r in orderable if r["type"] == "P"]
    print(f"Sheet rows:                {len(all_rows)}  ({len(rows)} written, {len(skipped)} without a LOINC code)")
    print(f"ActivityDefinition:        {len(orderable)}  ({len(profiles)} profiles, {len(orderable) - len(profiles)} single tests)")
    print(f"ChargeItemDefinition:      {len(orderable)}  ({sum(1 for r in orderable if number(r['price']) == 0)} with a price of 0)")
    print(f"ObservationDefinition:     {sum(1 for r in rows if r['type'] != 'P')}")
    print(f"SpecimenDefinition:        {len(used)}  ({len(used & set(NEW_SPECIMENS))} new)")
    print(f"ValueSets:                 {len(sections)} sections + 1 combined")
    print(f"Written to:                {OUT}")
    if "--report" in sys.argv:
        print(f"\nNot written (no LOINC code), {len(skipped)}:")
        for r in skipped:
            print(f"  {r['section']}: {r['name']} ({r['price'] or '-'})  {r['note']}")
        if dropped_members:
            print(f"\nProfile members left out because they are not written, {len(dropped_members)}:")
            for line in dropped_members:
                print("  ", line)
        print(f"\nSame LOINC code as a test of data/Kumaran/definitions, {len(overlap)}:")
        for name, other in overlap:
            print(f"  {name}  =  {other}")


if __name__ == "__main__":
    main()
