#!/bin/sh
# Seeds the data the Kumaran clinic gave us (data/Kumaran/client-data), kept apart from the older
# Kumaran seed (seed-kumaran.sh). One block per subject; medications will be added here later.
# Run AFTER seed-all.sh (the value sets list LOINC codes, which must already be loaded).
# Everything is idempotent, safe to re-run.
#
#   laboratory:
#     1. the value sets: every test (kumaran-lab-tests) and one per section of the clinic's list
#     2. the definitions and prices (ObservationDefinition, SpecimenDefinition, ActivityDefinition,
#        ChargeItemDefinition), written through the server's own API code
#   medications (the clinic's stock list):
#     3. its code system (kumaran-medicines) and the value sets (all medicines, one per form)
#     4. the Medication resources and their prices (ChargeItemDefinition)
#
# Arguments go to the definitions seed, for example:
#   --dry-run          check the files only, write nothing
#   --org <id>         the clinic's organisation id (found by itself when there is only one)
#   --update           also update records that already exist
set -e

LAB=data/Kumaran/client-data/laboratory/generated
MED=data/Kumaran/client-data/medications/generated

echo "=== Kumaran client data seeding started ==="

echo "[laboratory 1/2] Value sets (all tests and one per section)..."
python -m app.terminology.import_.cli --source fhir-r4 --file "$LAB/valuesets"

echo "[laboratory 2/2] Definitions and prices..."
python scripts/kumaran_definitions/seed.py --dir "$LAB/definitions" "$@"

echo "[medications 1/2] Code system and value sets (all medicines and one per form)..."
python -m app.terminology.import_.cli --source fhir-r4 --file "$MED/terminology"

echo "[medications 2/2] Medicines and their prices..."
python scripts/kumaran_definitions/seed.py --dir "$MED/definitions" "$@"

echo "=== Kumaran client data seeding complete ==="
