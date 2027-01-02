"""Build the Kumaran medicine files from the clinic's own stock list (data/Kumaran/client-data/medications/stock.csv).

Input   data/Kumaran/client-data/medications/stock.csv   one row per product of the clinic's stock (edit this in Excel)
Output  data/Kumaran/client-data/medications/generated/   (deleted and rewritten on every run: never edit it by hand)
          terminology/CodeSystem-kumaran-medicines.json   the clinic's own code system: one code per product (the stock number)
          terminology/ValueSet-kumaran-medicines.json     every medicine of the list, and one value set per form (tablets, capsules ...)
          definitions/medications/rx-<code>.json          one Medication per product: what it is (name, form)
          definitions/charge-item-definitions/charge-rx-<code>.json   its price per tablet, vial ... (FHIR R5), `instance` = the Medication

The codes are the clinic's own product numbers (brands have no RxNorm or SNOMED code), in the code system
https://hms.drgodly.com/fhir/CodeSystem/kumaran-medicines. The price definition carries "<that system>|<code>" as an identifier,
which is how the console finds the price of a prescribed medicine.

Columns of stock.csv
  code       the clinic's stock number (4 digits), the code of the medicine
  name       the brand as the clinic writes it (this is what the doctor sees)
  type       the stock list's product type (TAB, CAP, INJ ...), kept for reference
  kind       medicine | supply   (supplies are gloves, stents, syringes ...: they are not written; the sheet keeps them)
  form       tablet, capsule, injection, syrup or suspension, liquid, infusion, sachet, ointment ... (medicines only)
  unit       what one priced unit is: tablet, capsule, injection, bottle ... ("Price per <unit>")
  group      the value set it belongs to: tablets, capsules, injections, liquids, iv-fluids, others
  composition  the generic name from the stock list, when it looked usable (searchable; UNCHECKED, see the README)
  price_inr  the selling price (MRP) of one unit in rupees; a medicine with no price is listed and left out

Run from the fhir-server folder (no database needed):
  uv run python scripts/kumaran_client_medications/build.py
  uv run python scripts/kumaran_client_medications/build.py --console ../hms-console/src/modules/shared/config/medications.json
      (also writes the console's picker config: the clinic's name and group for each code; never edit that file by hand)
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = ROOT / "data" / "Kumaran" / "client-data" / "medications"
SHEET = HOME / "stock.csv"
OUT = HOME / "generated"

BASE = "https://hms.drgodly.com/fhir"
CODE_SYSTEM = f"{BASE}/CodeSystem/kumaran-medicines"
ID_SYSTEM = f"{BASE}/identifier/medication-catalogue"
CHARGE_ID_SYSTEM = f"{BASE}/identifier/charge-definition"
PUBLISHER = "Kumaran Gastro and Liver Care Center"
PRICE_DATE = "2026-12-28"
SYNONYM_USE = {"system": "http://snomed.info/sct", "code": "900000000000013009", "display": "Synonym"}
GROUP_TITLES = {
    "tablets": "Tablets",
    "capsules": "Capsules",
    "injections": "Injections",
    "liquids": "Syrups and liquids",
    "iv-fluids": "IV fluids",
    "others": "Other forms (sachets, ointments, suppositories ...)",
}


def pascal(text: str) -> str:
    return "".join(p[:1].upper() + p[1:] for p in re.split(r"[^A-Za-z0-9]+", text) if p)


def number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else round(float(value), 2)


def read_rows() -> list[dict]:
    with SHEET.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write(path: Path, resource: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(resource, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def coding(row: dict) -> dict:
    return {"system": CODE_SYSTEM, "code": row["code"], "display": row["name"]}


def medication(row: dict) -> dict:
    return {
        "resourceType": "Medication",
        "identifier": [{"system": ID_SYSTEM, "value": f"rx-{row['code']}"}],
        "code": {"coding": [coding(row)], "text": row["name"]},
        "status": "active",
        "form": {"text": row["form"]},
    }


def charge(row: dict) -> dict:
    name = row["name"]
    return {
        "resourceType": "ChargeItemDefinition",
        "url": f"{BASE}/ChargeItemDefinition/charge-rx-{row['code']}",
        "identifier": [
            {"system": CHARGE_ID_SYSTEM, "value": f"charge-rx-{row['code']}"},
            {"system": CODE_SYSTEM, "value": row["code"]},
        ],
        "version": "1.0.0",
        "name": f"ChargeRx{row['code']}Medicine",
        "title": f"{name}: charge",
        "status": "active",
        "experimental": False,
        "date": PRICE_DATE,
        "publisher": PUBLISHER,
        "description": f"What the clinic charges for one {row['unit']} of {name}: the selling price (MRP) in its stock list, in Indian rupees.",
        "jurisdiction": [{"coding": [{"system": "urn:iso:std:iso:3166", "code": "IN", "display": "India"}]}],
        "code": {"coding": [coding(row)], "text": name},
        "instance": [{"reference": f"Medication/rx-{row['code']}", "display": name}],
        "applicability": [{"effectivePeriod": {"start": PRICE_DATE}}],
        "propertyGroup": [
            {
                "priceComponent": [
                    {
                        "type": "base",
                        "code": {"text": f"Price per {row['unit']}"},
                        "amount": {"value": number(row["price_inr"]), "currency": "INR"},
                    }
                ]
            }
        ],
    }


def concept(row: dict) -> dict:
    item: dict = {"code": row["code"], "display": row["name"]}
    if row["composition"]:
        item["designation"] = [{"language": "en", "use": SYNONYM_USE, "value": row["composition"]}]
    return item


def value_set(slug: str, title: str, description: str, rows: list[dict]) -> dict:
    return {
        "resourceType": "ValueSet",
        "id": f"kumaran-medicines{slug}",
        "url": f"{BASE}/ValueSet/kumaran-medicines{slug}",
        "version": "1.0.0",
        "name": f"KumaranMedicines{pascal(slug)}",
        "title": title,
        "status": "active",
        "publisher": PUBLISHER,
        "description": description,
        "compose": {"include": [{"system": CODE_SYSTEM, "concept": [concept(r) for r in rows]}]},
    }


CONSOLE_GROUPS = {"tablets": "tablets", "capsules": "capsules", "injections": "injections", "liquids": "liquids", "iv-fluids": "ivFluids", "others": "others"}


def console_config(built: list[dict]) -> dict:
    """What the console's medicine picker needs beyond the value set: the group of each code and its generic name (searchable)."""
    groups = []
    for slug, group_id in CONSOLE_GROUPS.items():
        codes = []
        for r in built:
            if r["group"] != slug:
                continue
            entry = {"system": "kumaran", "code": r["code"], "name": r["name"], "brands": []}
            if r["composition"]:
                entry["generic"] = r["composition"]
            codes.append(entry)
        if codes:
            groups.append({"id": group_id, "codes": codes})
    return {"valueSet": {"id": "kumaran-medicines", "url": f"{BASE}/ValueSet/kumaran-medicines"}, "groups": groups}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the medicine files from stock.csv (see the top of this file).")
    parser.add_argument("--console", help="also write the console's picker config to this file")
    args = parser.parse_args()
    rows = read_rows()
    problems: list[str] = []
    codes = [r["code"] for r in rows]
    for code in {c for c in codes if codes.count(c) > 1}:
        problems.append(f"the code {code} appears twice")

    medicines = [r for r in rows if r["kind"] == "medicine"]
    unpriced = [r for r in medicines if not r["price_inr"].strip()]
    built = [r for r in medicines if r["price_inr"].strip()]
    for r in built:
        for column in ("form", "unit", "group"):
            if not r[column].strip():
                problems.append(f"{r['code']} {r['name']}: no {column}")
        if r["group"] not in GROUP_TITLES:
            problems.append(f"{r['code']} {r['name']}: unknown group {r['group']!r}")
        try:
            if float(r["price_inr"]) <= 0:
                problems.append(f"{r['code']} {r['name']}: the price must be above 0")
        except ValueError:
            problems.append(f"{r['code']} {r['name']}: the price {r['price_inr']!r} is not a number")
    if problems:
        raise SystemExit("\n".join(problems))

    if OUT.exists():
        shutil.rmtree(OUT)
    for r in built:
        write(OUT / "definitions" / "medications" / f"rx-{r['code']}.json", medication(r))
        write(OUT / "definitions" / "charge-item-definitions" / f"charge-rx-{r['code']}.json", charge(r))

    write(
        OUT / "terminology" / "CodeSystem-kumaran-medicines.json",
        {
            "resourceType": "CodeSystem",
            "id": "kumaran-medicines",
            "url": CODE_SYSTEM,
            "version": "1.0.0",
            "name": "KumaranMedicines",
            "title": "Kumaran medicines (the clinic's stock numbers)",
            "status": "active",
            "content": "complete",
            "publisher": PUBLISHER,
            "description": "The medicines the clinic keeps in stock. The code is the clinic's own stock number.",
            "concept": [{"code": r["code"], "display": r["name"], "definition": f"{r['name']} ({r['form']})"} for r in built],
        },
    )
    write(
        OUT / "terminology" / "ValueSet-kumaran-medicines.json",
        value_set("", "Kumaran medicines: all", "Every medicine of the clinic's stock list that has a price (the clinic's product codes). Bind MedicationRequest.medication to this one.", built),
    )
    for slug, title in GROUP_TITLES.items():
        members = [r for r in built if r["group"] == slug]
        if members:
            write(
                OUT / "terminology" / f"ValueSet-kumaran-medicines-{slug}.json",
                value_set(f"-{slug}", f"Kumaran medicines: {title}", f"The clinic's {title.lower()} (its product codes).", members),
            )

    if args.console:
        Path(args.console).write_text(json.dumps(console_config(built), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"console config written to {args.console}")
    print(f"{len(rows)} products in the sheet: {len(built)} medicines written, {len(unpriced)} medicines left out (no price), {len(rows) - len(medicines)} supplies left out")
    for r in unpriced:
        print(f"  no price: {r['code']} {r['name']}")


if __name__ == "__main__":
    main()
