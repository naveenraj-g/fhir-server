"""Remove the OLD Kumaran lab definitions from the FHIR server (the set in data/Kumaran/definitions), after the new
laboratory catalogue (data/Kumaran/client-data/laboratory) has replaced it.

What goes, for every old test that is NOT a scan:
  - its ChargeItemDefinition (the price),
  - the ActivityDefinition itself,
  - its ObservationDefinitions (result fields), unless a definition that stays also uses them.

What stays: the scans (the tests whose LOINC code is in data/Kumaran/ValueSet-kumaran-imaging-studies.json) with their
prices, every SpecimenDefinition (the new catalogue shares six of them), every Medication and its price, and everything
the new catalogue created (its identifiers start with lab- / lobs-). Value sets are not touched.

A record is found by the identifier that the OLD file carries, so nothing else can be removed. Deleting is permanent
(the server has no undo): BACK UP THE DATABASE FIRST. Without --yes nothing is deleted; the script only lists what it would.

Run (from the fhir-server folder, or in the image):
  python scripts/kumaran_definitions/remove_old_lab.py              # list what would go
  python scripts/kumaran_definitions/remove_old_lab.py --yes        # delete it
  python scripts/kumaran_definitions/remove_old_lab.py --org <id>   # when the database has more than one organisation
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import seed  # noqa: E402  (the seeder's file reading and server helpers are reused)

ROOT = seed.ROOT
IMAGING_SET = ROOT / "data" / "Kumaran" / "ValueSet-kumaran-imaging-studies.json"
NEW_PREFIXES = ("lab-", "lobs-", "charge-lab-", "spec-")
PERMISSIONS = [
    f"{resource}:{action}"
    for resource in ("observation_definition", "activity_definition", "charge_item_definition")
    for action in ("read", "delete")
]


def imaging_codes() -> set[str]:
    data = json.loads(IMAGING_SET.read_text(encoding="utf-8"))
    return {c["code"] for inc in data["compose"]["include"] for c in inc.get("concept", [])}


def loinc_of(activity: dict) -> str | None:
    for item in activity.get("identifier") or []:
        if item.get("system") == "http://loinc.org":
            return item.get("value")
    return None


def plan(files: dict[str, list[dict]], scans: set[str]) -> dict[str, list[str]]:
    """Identifier values (of the old files) to delete, per type. Pure: reads nothing but the files."""
    activities = files["ActivityDefinition"]
    removed = {seed.identifier_of(a) for a in activities if loinc_of(a) not in scans}
    kept = [a for a in activities if seed.identifier_of(a) not in removed]

    still_used: set[str] = set()
    for activity in kept:
        for req in activity.get("observationResultRequirement") or []:
            still_used.add(req.get("reference", "").split("/", 1)[-1])
    observations = {
        ref
        for a in activities
        if seed.identifier_of(a) in removed
        for ref in (r.get("reference", "").split("/", 1)[-1] for r in a.get("observationResultRequirement") or [])
        if ref and ref not in still_used
    }
    charges = [
        seed.identifier_of(c)
        for c in files["ChargeItemDefinition"]
        if any(i.get("reference", "") == f"ActivityDefinition/{a}" for i in c.get("instance") or [] for a in removed)
    ]
    plan_ = {
        "ChargeItemDefinition": sorted(charges),
        "ActivityDefinition": sorted(removed),
        "ObservationDefinition": sorted(observations),
    }
    for values in plan_.values():
        for value in values:
            if value.startswith(NEW_PREFIXES):  # a new-catalogue record must never be in this list
                raise SystemExit(f"Refusing to continue: {value} looks like a new-catalogue identifier.")
    return plan_


async def run(args) -> None:
    os.environ["ROUTES__ENABLED"] = json.dumps(["activity_definition", "observation_definition", "charge_item_definition"])

    from httpx import ASGITransport, AsyncClient

    from app.auth.dependencies import get_current_user
    from app.main import app, mount_routers
    from app.middleware.rate_limit import RateLimitMiddleware

    async def no_rate_limit(self, request, call_next):
        return await call_next(request)

    RateLimitMiddleware.dispatch = no_rate_limit

    org = args.org or await seed.find_organisation()
    print(f"Organisation: {org}")

    async def acting_user(request: seed.Request) -> None:
        request.state.user = {"sub": seed.SEED_USER, "activeOrganizationId": org, "permissions": PERMISSIONS}

    mount_routers(app)
    app.dependency_overrides[get_current_user] = acting_user

    files = seed.load_files(Path(args.dir))
    todo = plan(files, imaging_codes())
    paths = {"ChargeItemDefinition": "charge-item-definitions", "ActivityDefinition": "activity-definitions", "ObservationDefinition": "observation-definitions"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://seed", timeout=120) as client:
        for resource_type in ("ChargeItemDefinition", "ActivityDefinition", "ObservationDefinition"):
            on_server = await seed.existing_ids(client, paths[resource_type])
            found = [(value, on_server[value]) for value in todo[resource_type] if value in on_server]
            print(f"{resource_type}: {len(todo[resource_type])} in the old files, {len(found)} on the server")
            for value, server_id in found:
                if not args.yes:
                    print(f"  would delete {value} (id {server_id})")
                    continue
                response = await client.delete(f"{seed.API}/{paths[resource_type]}/{server_id}")
                if response.status_code not in (200, 204):
                    raise SystemExit(f"{value}: could not delete: {seed.explain(response)}")
            if args.yes:
                print(f"  deleted {len(found)}")
    print("Done." if args.yes else "Nothing was deleted (add --yes to delete). Back up the database first.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Remove the old Kumaran lab definitions (see the top of this file).")
    parser.add_argument("--dir", default=str(seed.DEFAULT_DIR), help="folder with the OLD definition files")
    parser.add_argument("--org", help="organisation (tenant) id; found by itself when the database has only one")
    parser.add_argument("--yes", action="store_true", help="really delete (without it the script only lists)")
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
