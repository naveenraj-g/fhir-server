"""Clear the clinical data of the FHIR database and keep the clinic's master data.

KEPT (never touched): the administration resources and everything below them:
  Organization, Location, HealthcareService, Practitioner, PractitionerRole, Medication, CareTeam,
  ActivityDefinition, SpecimenDefinition, ObservationDefinition, ChargeItemDefinition, PlanDefinition.
Every `terminology_*` table (code systems, concepts, value sets, bindings) is kept too. The migration
table is not a FHIR resource table, so it is out of reach.

CLEARED: every other resource table: patients, appointments, encounters, orders, specimens, observations,
reports, imaging, prescriptions, dispenses, charges, invoices, notes, conditions, questionnaire answers,
document references, and the resource types the app does not use (they should be empty anyway).

How: the FHIR server has no ON DELETE CASCADE in the database (the app deletes children in code), so
the script reads the table links from the models, builds the list of tables to keep (a kept resource
and all its sub tables) and clears everything else with ONE `TRUNCATE` in ONE transaction. If any
table that is kept points into a table that is cleared, Postgres refuses and nothing changes (no
CASCADE is used, on purpose).

Run it through the image (on the VPS, from the fhir-server folder), see `just vps-clinical-reset`:
  just vps-clinical-reset                 # dry run: shows the row counts, changes nothing
  just vps-clinical-reset --yes           # clears them
  just vps-clinical-reset --yes --reset-ids   # also restart the public numbers (patients from 10001 ...)
  just vps-clinical-reset --keep endpoint # keep one more resource (and its sub tables); repeatable

BACK UP FIRST. This cannot be undone:
  docker exec <postgres container> pg_dump -U <user> -Fc <database> > fhir-before-reset.dump
Stop the apps that write (console, gateway, HMS server) while it runs.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import pkgutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import text  # noqa: E402

# The administration resources. Their sub tables (found from the foreign keys) are kept with them.
KEEP_ROOTS = [
    "organization",
    "location",
    "healthcare_service",
    "practitioner",
    "practitioner_role",
    "medication",
    "care_team",
    "activity_definition",
    "specimen_definition",
    "observation_definition",
    "charge_item_definition",
    "plan_definition",
]

# Tables the script must always clear, so a typo in --keep can never keep the clinical data.
MUST_CLEAR = [
    "patient",
    "appointment",
    "encounter",
    "service_request",
    "task",
    "specimen",
    "observation",
    "diagnostic_report",
    "imaging_study",
    "medication_request",
    "medication_dispense",
    "charge_item",
    "invoice",
    "composition",
    "condition",
    "questionnaire_response",
    "document_reference",
]


def load_metadata():
    import app.models as models
    from app.core.database import FHIRBase

    for module in pkgutil.walk_packages(models.__path__, "app.models."):
        importlib.import_module(module.name)
    return FHIRBase.metadata


def descendants(tables, name: str) -> set[str]:
    """The table and every table that points at it, directly or further down."""
    children: dict[str, set[str]] = {}
    for table in tables.values():
        for fk in table.foreign_keys:
            children.setdefault(fk.column.table.name, set()).add(table.name)
    found = {name}
    stack = [name]
    while stack:
        for child in children.get(stack.pop(), ()):
            if child not in found:
                found.add(child)
                stack.append(child)
    return found


def plan(extra_keep: list[str]):
    tables = load_metadata().tables
    roots = KEEP_ROOTS + extra_keep
    unknown = [r for r in roots + MUST_CLEAR if r not in tables]
    if unknown:
        sys.exit(f"Not a table in the models: {', '.join(unknown)}")

    keep: set[str] = set()
    for root in roots:
        keep |= descendants(tables, root)

    # Terminology (code systems, concepts, value sets, bindings, closure) lives in these models too: always kept.
    keep |= {name for name in tables if name.startswith("terminology_")}

    # The clinical data must never end up in the keep list.
    clash = sorted(set(MUST_CLEAR) & keep)
    if clash:
        sys.exit(f"Refusing: these would be kept, but hold clinical data: {', '.join(clash)}")

    clear = sorted(set(tables) - keep)
    return sorted(keep), clear


def quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--yes", action="store_true", help="really clear the data (without it: dry run)")
    parser.add_argument("--reset-ids", action="store_true", help="also restart the public numbers (patient 10001, ...)")
    parser.add_argument("--keep", action="append", default=[], metavar="TABLE", help="keep one more resource table and its sub tables")
    args = parser.parse_args()

    keep, clear = plan(args.keep)

    from app.core.config import settings
    from app.core.database import Database

    database = Database(settings.FHIR_DATABASE_URL)
    try:
        async with database.engine.connect() as conn:
            existing = {
                row[0]
                for row in await conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = current_schema()")
                )
            }
            missing = [t for t in clear if t not in existing]
            clear = [t for t in clear if t in existing]
            keep = [t for t in keep if t in existing]

            counts: dict[str, int] = {}
            for table in clear + keep:
                counts[table] = (await conn.execute(text(f"SELECT count(*) FROM {quoted(table)}"))).scalar_one()

            filled = [(t, counts[t]) for t in clear if counts[t]]
            print(f"Tables kept:    {len(keep)}  ({sum(counts[t] for t in keep)} rows, not touched)")
            print(f"Tables cleared: {len(clear)}  ({sum(n for _, n in filled)} rows in {len(filled)} of them)")
            if missing:
                print(f"(In the models but not in this database, skipped: {len(missing)})")
            print()
            print("Rows that will be removed:")
            for table, n in sorted(filled, key=lambda x: -x[1]):
                print(f"  {n:>8}  {table}")
            print()
            print("Rows that stay (resources):")
            for table in keep:
                if counts[table]:
                    print(f"  {counts[table]:>8}  {table}")

            if not args.yes:
                print("\nDry run: nothing was changed. Back up the database, then add --yes.")
                return 0

        # One transaction: all or nothing. No CASCADE: a kept table that points into a cleared one makes
        # Postgres refuse, and then nothing changes.
        async with database.engine.begin() as conn:
            await conn.execute(text("TRUNCATE TABLE " + ", ".join(quoted(t) for t in clear)))
            restarted = 0
            if args.reset_ids:
                for table in clear:
                    name = f"{table}_pub_seq"
                    found = (
                        await conn.execute(
                            text("SELECT 1 FROM pg_class WHERE relkind = 'S' AND relname = :n AND relnamespace = current_schema()::regnamespace"),
                            {"n": name},
                        )
                    ).first()
                    if found:
                        await conn.execute(text(f"ALTER SEQUENCE {quoted(name)} RESTART"))
                        restarted += 1
            print(f"\nCleared {len(clear)} tables." + (f" Restarted {restarted} number sequences." if args.reset_ids else ""))
        return 0
    finally:
        await database.disconnect()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
