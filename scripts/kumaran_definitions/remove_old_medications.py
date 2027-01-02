"""Remove the OLD Kumaran medicines from the FHIR server (the Medication resources of data/Kumaran/definitions/medications and
their prices), after the clinic's own stock list (data/Kumaran/client-data/medications) has replaced them.

What goes: every Medication that the OLD files define, and every ChargeItemDefinition whose `instance` is one of them.
What stays: the lab tests, the scans and their prices, the sample types, the new stock list's medicines (their identifiers
start with rx- / charge-rx-) and every value set (the old value set `kumaran-medications` is kept on purpose).

A record is found by the identifier that the OLD file carries, so nothing else can be removed. Deleting is permanent
(the server has no undo): BACK UP THE DATABASE FIRST. Without --yes nothing is deleted; the script only lists what it would.

Run (from the fhir-server folder, or in the image):
  python scripts/kumaran_definitions/remove_old_medications.py              # list what would go
  python scripts/kumaran_definitions/remove_old_medications.py --yes        # delete it
  python scripts/kumaran_definitions/remove_old_medications.py --org <id>   # when the database has more than one organisation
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

NEW_PREFIXES = ("rx-", "charge-rx-")
PERMISSIONS = [
    f"{resource}:{action}" for resource in ("medication", "charge_item_definition") for action in ("read", "delete")
]


def plan(files: dict[str, list[dict]]) -> dict[str, list[str]]:
    """Identifier values (of the old files) to delete, per type. Pure: reads nothing but the files."""
    medications = {seed.identifier_of(m) for m in files["Medication"]}
    charges = [
        seed.identifier_of(c)
        for c in files["ChargeItemDefinition"]
        if any(i.get("reference", "").startswith("Medication/") and i["reference"].split("/", 1)[1] in medications for i in c.get("instance") or [])
    ]
    result = {"ChargeItemDefinition": sorted(charges), "Medication": sorted(medications)}
    for values in result.values():
        for value in values:
            if value.startswith(NEW_PREFIXES):  # a record of the new stock list must never be in this list
                raise SystemExit(f"Refusing to continue: {value} looks like a new stock-list identifier.")
    return result


async def run(args) -> None:
    os.environ["ROUTES__ENABLED"] = json.dumps(["medication", "charge_item_definition"])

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
    todo = plan(files)
    paths = {"ChargeItemDefinition": "charge-item-definitions", "Medication": "medications"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://seed", timeout=120) as client:
        for resource_type in ("ChargeItemDefinition", "Medication"):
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
    parser = argparse.ArgumentParser(description="Remove the old Kumaran medicines (see the top of this file).")
    parser.add_argument("--dir", default=str(seed.DEFAULT_DIR), help="folder with the OLD definition files")
    parser.add_argument("--org", help="organisation (tenant) id; found by itself when the database has only one")
    parser.add_argument("--yes", action="store_true", help="really delete (without it the script only lists)")
    args = parser.parse_args()
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
