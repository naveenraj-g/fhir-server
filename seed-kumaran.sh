#!/bin/sh
# Seeds the Kumaran clinic's own data. Run AFTER seed-all.sh (the value sets list LOINC codes,
# which must already be loaded). Both steps are idempotent, safe to re-run.
#
#   1. The value sets: the three of orderable tests and scans and the one of medicines (names,
#      descriptions and synonyms are stored too, so they are searchable).
#   2. The lab definitions and prices (ObservationDefinition, SpecimenDefinition,
#      ActivityDefinition, ChargeItemDefinition) and the Medication resources with their
#      prices (ChargeItemDefinition per medicine).
#
# Arguments go to the definitions seed, for example:
#   --dry-run          check the files only, write nothing
#   --org <id>         the clinic's organisation id (found by itself when there is only one)
#   --update           also update records that already exist
set -e

echo "=== Kumaran seeding started ==="

echo "[1/2] Value sets (orderable services, pathology tests, imaging studies, medicines)..."
python -m app.terminology.import_.cli --source fhir-r4 --file data/Kumaran

echo "[2/2] Definitions, prices and medicines..."
python scripts/kumaran_definitions/seed.py "$@"

echo "=== Kumaran seeding complete ==="
