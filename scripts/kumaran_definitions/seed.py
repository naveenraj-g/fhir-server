"""Seed the Kumaran laboratory definitions into the FHIR server.

Reads data/Kumaran/definitions/ and writes, in this order (each one points at the one before):

  1. ObservationDefinition  one per result value (analyte)
  2. SpecimenDefinition     one per kind of sample (tube)
  3. ActivityDefinition     one per orderable test or scan; links to its samples and its results
  4. Medication             one per medicine of the clinic's list (made by scripts/kumaran_medications/build.py); no links to the others
  5. ChargeItemDefinition   one per ActivityDefinition and one per Medication: its price (FHIR R5; `instance` points at the ActivityDefinition
                            or the Medication; the medicines' prices are made by the same build from medications/prices.csv)

The files refer to each other by their own ids ("SpecimenDefinition/spec-serum"), because the server hands
out its own numbers. This script writes them in order and swaps every such reference for the server's id.

It goes through the server's own API code (in this process, no network, no login), as the clinic's
organisation, so every record gets the same validation, indexing and ownership as one saved over HTTP.

Idempotent: every file carries an identifier (system .../identifier/lab-definition, or .../identifier/charge-definition for a price); a record that
already exists is left alone, or brought up to date with --update.

Run (from the fhir-server folder):
  uv run python scripts/kumaran_definitions/seed.py --dry-run     # check the files only
  uv run python scripts/kumaran_definitions/seed.py               # write what is missing
  uv run python scripts/kumaran_definitions/seed.py --update      # also update what exists

The organisation is found by itself (the one in the database, or the one that has patients); otherwise pass --org <id>.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import re
import sys
from pathlib import Path

from fastapi import Request  # module level on purpose: FastAPI reads the dependency's annotations from here

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

API = "/api/fhir/v1"
ID_SYSTEM = "https://hms.drgodly.com/fhir/identifier/lab-definition"
CHARGE_ID_SYSTEM = "https://hms.drgodly.com/fhir/identifier/charge-definition"
MEDICATION_ID_SYSTEM = "https://hms.drgodly.com/fhir/identifier/medication-catalogue"
DEFAULT_DIR = ROOT / "data" / "Kumaran" / "definitions"
SEED_USER = "system:seed-kumaran-definitions"

# (resource type, folder in the definitions directory, API path), in the order they must be written.
KINDS = [
    ("ObservationDefinition", "observation-definitions", "observation-definitions"),
    ("SpecimenDefinition", "specimen-definitions", "specimen-definitions"),
    ("ActivityDefinition", "activity-definitions", "activity-definitions"),
    ("Medication", "medications", "medications"),
    ("ChargeItemDefinition", "charge-item-definitions", "charge-item-definitions"),
]
PERMISSIONS = [
    f"{resource}:{action}"
    for resource in ("observation_definition", "specimen_definition", "activity_definition", "charge_item_definition", "medication")
    for action in ("create", "read", "update")
]

_LOCAL_REFERENCE = re.compile(r"^(ObservationDefinition|SpecimenDefinition|ActivityDefinition|Medication)/(.+)$")
PRICED_TYPES = ("ActivityDefinition", "Medication")  # what a ChargeItemDefinition's `instance` may point at here


# ── Files ──────────────────────────────────────────────────────────────────


def identifier_of(resource: dict) -> str | None:
    """Our identifier value (a SpecimenDefinition has one Identifier, the others a list). A price has its own system."""
    raw = resource.get("identifier")
    for item in [raw] if isinstance(raw, dict) else (raw or []):
        if item.get("system") in (ID_SYSTEM, CHARGE_ID_SYSTEM, MEDICATION_ID_SYSTEM):
            return item.get("value")
    return None


def load_files(directory: Path) -> dict[str, list[dict]]:
    found: dict[str, list[dict]] = {}
    for resource_type, folder, _ in KINDS:
        items = []
        for path in sorted((directory / folder).glob("*.json")):
            resource = json.loads(path.read_text(encoding="utf-8"))
            if resource.get("resourceType") != resource_type:
                raise SystemExit(f"{path.name}: expected a {resource_type}, found {resource.get('resourceType')}")
            if not identifier_of(resource):
                raise SystemExit(f"{path.name}: no identifier with the system {ID_SYSTEM}, {CHARGE_ID_SYSTEM} or {MEDICATION_ID_SYSTEM}")
            resource["_file"] = path.name
            items.append(resource)
        found[resource_type] = items
    return found


def check_files(files: dict[str, list[dict]]) -> list[str]:
    """Problems that can be found without a database: duplicate identifiers and references to nothing."""
    problems: list[str] = []
    known: dict[str, set[str]] = {}
    for resource_type, items in files.items():
        seen: set[str] = set()
        for item in items:
            value = identifier_of(item)
            if value in seen:
                problems.append(f"{item['_file']}: the identifier {value} appears twice")
            seen.add(value)
        known[resource_type] = seen

    # Prices and what they price stay in step: every ActivityDefinition and every Medication has exactly one
    # ChargeItemDefinition pointing at it, and the reverse.
    priced: dict[str, int] = {}
    for charge in files.get("ChargeItemDefinition", []):
        targets = [i.get("reference", "") for i in charge.get("instance") or []]
        if len(targets) != 1 or targets[0].split("/", 1)[0] not in PRICED_TYPES:
            problems.append(f"{charge['_file']}: `instance` must be exactly one ActivityDefinition or Medication")
            continue
        priced[targets[0]] = priced.get(targets[0], 0) + 1
        components = [c for g in charge.get("propertyGroup") or [] for c in g.get("priceComponent") or []]
        if not any(c.get("type") == "base" and (c.get("amount") or {}).get("currency") == "INR" for c in components):
            problems.append(f"{charge['_file']}: no base price in INR")
    for resource_type in PRICED_TYPES:
        for item in files.get(resource_type, []):
            count = priced.get(f"{resource_type}/{identifier_of(item)}", 0)
            if count != 1:
                problems.append(f"{item['_file']}: has {count} charge definitions (it needs exactly one)")

    def walk(node, file):
        if isinstance(node, dict):
            ref = node.get("reference")
            if isinstance(ref, str) and (m := _LOCAL_REFERENCE.match(ref)) and m.group(2) not in known[m.group(1)]:
                problems.append(f"{file}: points at {ref}, which no file defines")
            for value in node.values():
                walk(value, file)
        elif isinstance(node, list):
            for value in node:
                walk(value, file)

    for items in files.values():
        for item in items:
            walk(item, item["_file"])
    return problems


def with_server_ids(resource: dict, ids: dict[str, dict[str, str]]) -> dict:
    """A copy ready to send: our own ids in references swapped for the ids the server gave, and the helper key removed."""
    body = copy.deepcopy(resource)
    body.pop("_file", None)

    def walk(node):
        if isinstance(node, dict):
            ref = node.get("reference")
            if isinstance(ref, str) and (m := _LOCAL_REFERENCE.match(ref)):
                node["reference"] = f"{m.group(1)}/{ids[m.group(1)][m.group(2)]}"
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(body)
    return body


# ── Server ─────────────────────────────────────────────────────────────────


def explain(response) -> str:
    try:
        issues = response.json().get("issue", [])
        text = "; ".join(i.get("diagnostics") or (i.get("details") or {}).get("text") or i.get("code", "") for i in issues)
    except Exception:  # noqa: BLE001 - only for the message
        text = ""
    return f"HTTP {response.status_code}: {text or response.text[:300]}"


async def existing_ids(client, path: str) -> dict[str, str]:
    """identifier value -> server id, for every record of that type this organisation already has."""
    found: dict[str, str] = {}
    offset = 0
    while True:
        response = await client.get(f"{API}/{path}/", params={"_count": 100, "_offset": offset})
        if response.status_code != 200:
            raise SystemExit(f"Could not list {path}: {explain(response)}")
        entries = [e["resource"] for e in response.json().get("entry") or [] if e.get("search", {}).get("mode", "match") == "match"]
        for resource in entries:
            value = identifier_of(resource)
            if value:
                found[value] = str(resource["id"])
        if len(entries) < 100:
            return found
        offset += 100


async def seed(client, files: dict[str, list[dict]], *, update: bool = False, say=print) -> dict[str, dict[str, int]]:
    """Writes every file in order. Returns counts per type: created, updated, kept."""
    ids: dict[str, dict[str, str]] = {}
    totals: dict[str, dict[str, int]] = {}
    for resource_type, _, path in KINDS:
        already = await existing_ids(client, path)
        ids[resource_type] = {}
        counts = totals[resource_type] = {"created": 0, "updated": 0, "kept": 0}
        for item in files[resource_type]:
            value = identifier_of(item)
            body = with_server_ids(item, ids)
            if value in already:
                ids[resource_type][value] = already[value]
                if update:
                    response = await client.patch(f"{API}/{path}/{already[value]}", json=body)
                    if response.status_code != 200:
                        raise SystemExit(f"{item['_file']}: could not update: {explain(response)}")
                    counts["updated"] += 1
                else:
                    counts["kept"] += 1
                continue
            response = await client.post(f"{API}/{path}/", json=body)
            if response.status_code != 201:
                raise SystemExit(f"{item['_file']}: could not create: {explain(response)}")
            ids[resource_type][value] = str(response.json()["id"])
            counts["created"] += 1
        say(f"  {resource_type}: {counts['created']} created, {counts['updated']} updated, {counts['kept']} already there")
    return totals


# ── Run ────────────────────────────────────────────────────────────────────


def acting_as(org: str):
    """The stand-in for the server's login check: every request is the seeding user, acting for `org`, with only the
    permissions this script needs. (The tests use it too, so the script's own login path is the one that is tested.)"""

    async def dependency(request: Request) -> None:
        request.state.user = {"sub": SEED_USER, "activeOrganizationId": org, "permissions": PERMISSIONS}

    return dependency


async def find_organisation() -> str:
    """The organisation (tenant) that owns the clinic's data: the only one in the database, or when there are
    several, the only one that has patients."""
    import asyncpg

    from app.core.config import settings

    connection = await asyncpg.connect(settings.FHIR_DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://"))
    try:
        tenants = sorted(str(r["tenant_id"]) for r in await connection.fetch("SELECT DISTINCT tenant_id FROM organization WHERE tenant_id IS NOT NULL"))
        if len(tenants) > 1:
            with_patients = {str(r["tenant_id"]) for r in await connection.fetch("SELECT DISTINCT tenant_id FROM patient WHERE tenant_id IS NOT NULL")}
            tenants = [t for t in tenants if t in with_patients]
    finally:
        await connection.close()
    if len(tenants) == 1:
        return tenants[0]
    raise SystemExit(
        "No organisation found in this database." if not tenants else f"More than one organisation here ({', '.join(tenants)}). Pass --org <id>."
    )


async def run(args) -> None:
    # Only the five routers this script needs; set before the app is imported.
    os.environ["ROUTES__ENABLED"] = json.dumps(["activity_definition", "observation_definition", "specimen_definition", "charge_item_definition", "medication"])

    from httpx import ASGITransport, AsyncClient

    from app.auth.dependencies import get_current_user
    from app.main import app, mount_routers
    from app.middleware.rate_limit import RateLimitMiddleware

    async def no_rate_limit(self, request, call_next):  # about a hundred calls in one minute is expected here
        return await call_next(request)

    RateLimitMiddleware.dispatch = no_rate_limit

    org = args.org or await find_organisation()
    print(f"Organisation: {org}")

    mount_routers(app)
    app.dependency_overrides[get_current_user] = acting_as(org)
    files = load_files(Path(args.dir))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://seed", timeout=120) as client:
        await seed(client, files, update=args.update)


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the Kumaran lab definitions (see the top of this file).")
    parser.add_argument("--dir", default=str(DEFAULT_DIR), help="folder with the definition files")
    parser.add_argument("--org", help="organisation (tenant) id; found by itself when the database has only one")
    parser.add_argument("--update", action="store_true", help="also update records that already exist")
    parser.add_argument("--dry-run", action="store_true", help="only check the files, write nothing")
    args = parser.parse_args()

    files = load_files(Path(args.dir))
    problems = check_files(files)
    for resource_type, items in files.items():
        print(f"{resource_type}: {len(items)} files")
    if problems:
        print("\n".join(problems))
        raise SystemExit(1)
    print("Files are consistent.")
    if args.dry_run:
        return
    asyncio.run(run(args))
    print("Done.")


if __name__ == "__main__":
    main()
