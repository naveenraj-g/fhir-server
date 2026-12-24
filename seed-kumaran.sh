#!/bin/sh
# Seeds the Kumaran clinic's own data. Run AFTER seed-all.sh (the value sets list LOINC codes,
# which must already be loaded). Both steps are idempotent, safe to re-run.
#
#   1. The three value sets of orderable tests and scans (names, descriptions and synonyms
#      are stored too, so they are searchable).
#   2. The lab definitions and prices (ObservationDefinition, SpecimenDefinition,
#      ActivityDefinition, ChargeItemDefinition).
#
# Arguments go to the definitions seed, for example:
#   --dry-run          check the files only, write nothing
#   --org <id>         the clinic's organisation id (found by itself when there is only one)
#   --update           also update records that already exist
set -e

echo "=== Kumaran seeding started ==="

echo "[1/2] Value sets (orderable services, pathology tests, imaging studies)..."
python -m app.terminology.import_.cli --source fhir-r4 --file data/Kumaran

echo "[2/2] Definitions and prices..."
python scripts/kumaran_definitions/seed.py "$@"

echo "=== Kumaran seeding complete ==="
