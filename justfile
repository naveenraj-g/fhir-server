dev:
    uv run uvicorn app.main:app --port 8001 --reload

# ── Tests ─────────────────────────────────────────────────────────────────────

# Run all tests
test:
    uv run pytest tests/ -v

# Run all tests with quiet output
test-q:
    uv run pytest tests/ -q

# Run tests with verbose output
test-v:
    uv run pytest tests/ -v

# Run a specific test file or test by keyword
# Usage: just test-k patient
test-k K:
    uv run pytest tests/ -k "{{K}}" -v

start:
    uv run uvicorn app.main:app --host 0.0.0.0 --port 8001 --workers 2

# ── Terminology ───────────────────────────────────────────────────────────────

# ICD-10-CM — free, no account, ~72k codes, ~2 min
# Download: https://www.cms.gov/medicare/coding-billing/icd-10-codes
#   -> "FY2025 Code Descriptions in Tabular Order" ZIP -> extract icd10cm_codes_2025.txt
terminology-icd10cm FILE="terminology_data/icd10cm_codes_2026.txt":
    uv run python -m app.terminology.import_.cli --source icd10cm --file {{FILE}}

# RxNorm — free, no account, ~100k drugs, ~3 min
# Download: https://www.nlm.nih.gov/research/umls/rxnorm/docs/rxnormfiles.html
# You can download the RxNorm data here: https://uts.nlm.nih.gov/uts/login
#   -> "RxNorm Full Monthly Release" ZIP -> extract rrf/ folder
terminology-rxnorm FILE="terminology_data/rrf/RXNCONSO.RRF":
    uv run python -m app.terminology.import_.cli --source rxnorm --file {{FILE}}

# LOINC — free registration at loinc.org, ~100k codes, ~3 min
# Download: https://loinc.org/downloads/ -> "LOINC Table Core (CSV)"
terminology-loinc FILE="terminology_data/LoincTableCore.csv":
    uv run python -m app.terminology.import_.cli --source loinc --file {{FILE}}

# SNOMED CT — free UMLS account required, ~350k concepts + IS-A hierarchy, ~15 min
# Download: https://www.nlm.nih.gov/healthit/snomedct/us_edition.html
#   -> Register for UMLS -> download US Edition RF2 ZIP -> extract SnomedCT_*/ folder
terminology-snomed DIR="terminology_data/SnomedCT_USEdition/Snapshot/Terminology":
    uv run python -m app.terminology.import_.cli --source snomed --dir {{DIR}}

# SNOMED CT -> ICD-10-CM concept map — requires terminology-snomed AND terminology-icd10cm first
# Download: same UMLS/NLM account as terminology-snomed, "SNOMED CT to ICD-10-CM Resources" package
terminology-snomed-icd10cm-map FILE="terminology_data/SNOMED_CT_to_ICD-10-CM_Resources_20260301/tls_Icd10cmHumanReadableMap_US1000124_20260301.tsv":
    uv run python -m app.terminology.import_.cli --source snomed-icd10cm-map --file {{FILE}}

# FHIR R4 built-in code systems (already loaded — re-run to pick up HL7 spec updates)
# Download: curl -L https://hl7.org/fhir/R4/definitions.json.zip -o fhir-r4.zip
#   unzip fhir-r4.zip valuesets.json v3-codesystems.json v2-tables.json
# Load order matters:
#   1. v3-codesystems — loads http://terminology.hl7.org/ CodeSystems
#   2. v2-tables      — loads HL7 v2 CodeSystems (e.g. v2-0131 for patient-contactrelationship)
#   3. valuesets      — references both v3 and v2 systems in compose.include
#
# A ValueSet's explicit code lists (e.g. DocumentReference.type = LOINC codes) are linked to
# concepts that ALREADY EXIST when valuesets.json loads, so the ValueSets must load AFTER
# LOINC / SNOMED / RxNorm / ICD-10-CM. Hence the split below: terminology-all loads the small
# HL7 code systems first and the ValueSets last. Running terminology-fhir-r4 alone is fine
# once the big systems are loaded (and re-running it later re-links any missed codes).
terminology-fhir-r4: terminology-fhir-r4-codesystems terminology-fhir-r4-valuesets

# HL7 v3 and v2 CodeSystems — no dependency on the big terminologies
terminology-fhir-r4-codesystems:
    uv run python -m app.terminology.import_.cli --source fhir-r4 --file terminology_data/v3-codesystems.json
    uv run python -m app.terminology.import_.cli --source fhir-r4 --file terminology_data/v2-tables.json

# HL7 ValueSets — load AFTER every code system they list codes from (see above)
terminology-fhir-r4-valuesets:
    uv run python -m app.terminology.import_.cli --source fhir-r4 --file terminology_data/valuesets.json

# Kumaran clinic's own ValueSets (LOINC lists of orderable tests and imaging, see data/Kumaran/README.md).
# Needs LOINC loaded first (terminology-loinc). Not part of terminology-all: it is clinic data, not a standard.
# Idempotent; it only adds codes, never removes them.
terminology-kumaran-valuesets:
    uv run python -m app.terminology.import_.cli --source fhir-r4 --file data/Kumaran

# Kumaran clinic's lab definitions: one ObservationDefinition per result value, one SpecimenDefinition per kind of
# sample, one ActivityDefinition per orderable test or scan, and one ChargeItemDefinition (its price, FHIR R5) per
# ActivityDefinition, then one Medication per medicine with its own ChargeItemDefinition (price per tablet, vial ...)
# (data/Kumaran/definitions, see data/Kumaran/README.md).
# Writes through the server's own API code as the clinic's organisation (found by itself when the database has one).
# Idempotent. Pass flags after the name: `just kumaran-definitions-seed --dry-run` (check the files only),
# `--update` (also update what exists), `--org <id>` (when the database has more than one organisation).
kumaran-definitions-seed *ARGS:
    uv run python scripts/kumaran_definitions/seed.py {{ARGS}}

# Builds the Kumaran laboratory catalogue files (definitions, value sets, code system) from data/Kumaran/client-data/laboratory/catalogue.psv.
kumaran-lab-build *ARGS:
    uv run python scripts/kumaran_lab_catalogue/build.py {{ARGS}}

# Client-given data (data/Kumaran/client-data), kept apart from the older Kumaran seed above. Needs LOINC loaded first.
# The laboratory's value sets: every test (kumaran-lab-tests) and one per section. Idempotent, only adds codes.
terminology-kumaran-client-valuesets:
    uv run python -m app.terminology.import_.cli --source fhir-r4 --file data/Kumaran/client-data/laboratory/generated/valuesets

# The medicines' code system and value sets (from the clinic's stock list).
terminology-kumaran-client-medicine-valuesets:
    uv run python -m app.terminology.import_.cli --source fhir-r4 --file data/Kumaran/client-data/medications/generated/terminology

# The laboratory's definitions and prices, through the definitions seeder. Same flags: --dry-run, --update, --org <id>.
kumaran-client-definitions-seed *ARGS:
    uv run python scripts/kumaran_definitions/seed.py --dir data/Kumaran/client-data/laboratory/generated/definitions {{ARGS}}

# The medicines and their prices (from the clinic's stock list), through the same seeder.
kumaran-client-medicines-seed *ARGS:
    uv run python scripts/kumaran_definitions/seed.py --dir data/Kumaran/client-data/medications/generated/definitions {{ARGS}}

# Builds the medicine files from data/Kumaran/client-data/medications/stock.csv.
kumaran-medicine-stock-build:
    uv run python scripts/kumaran_client_medications/build.py

# Everything of the client-given data in one go (value sets, then definitions and prices, laboratory and medicines).
kumaran-client-seed *ARGS: terminology-kumaran-client-valuesets terminology-kumaran-client-medicine-valuesets
    just kumaran-client-definitions-seed {{ARGS}}
    just kumaran-client-medicines-seed {{ARGS}}

# Builds the Kumaran medicine files (a ValueSet and one Medication per row) from data/Kumaran/medications/formulary.csv.
# Looks up RxNorm and SNOMED CT codes in the terminology database. Flags: --write-codes (keep the codes in the sheet), --offline.
kumaran-medications-build *ARGS:
    uv run python scripts/kumaran_medications/build.py {{ARGS}}

# Seed FHIR R4 field bindings — maps resource.field → ValueSet (run after terminology-fhir-r4)
terminology-seed-bindings:
    uv run python -m app.terminology.seed_field_bindings

# Auto-seed ALL FHIR R4 field bindings from HL7 StructureDefinitions (preferred over manual seed)
# Requires: terminology_data/profiles-resources.json + terminology_data/profiles-types.json
terminology-seed-bindings-r4:
    uv run python -m app.terminology.seed_field_bindings_r4

# Load all terminologies in order (each is idempotent — safe to re-run)
# Order matters: the ValueSets (and then the field bindings that point at them) go LAST.
terminology-all: terminology-fhir-r4-codesystems terminology-icd10cm terminology-rxnorm terminology-loinc terminology-snomed terminology-snomed-icd10cm-map terminology-fhir-r4-valuesets terminology-seed-bindings-r4

# ── FHIR Profiles ─────────────────────────────────────────────────────────────
# Seeds scripts/data/profiling/ (see its README) into the fhir_profile table —
# base -> country -> organization layer chain, see
# docs/structure-definitions/12-three-layer-validation-architecture.md.

# Seed base-layer profiles (HL7's own StructureDefinitions, e.g. Organization)
fhir-profile-seed-base:
    uv run python scripts/profiling/seed_base_profiles.py

# Seed country-layer profiles (e.g. India's Organization profile) — depends on
# base being seeded first, since each row's parent_profile_id is resolved
# against the matching base row.
fhir-profile-seed-country: fhir-profile-seed-base
    uv run python scripts/profiling/seed_country_profiles.py

# Seed every known profile layer, in dependency order
fhir-profile-seed-all: fhir-profile-seed-base fhir-profile-seed-country

# ── VPS / Production ──────────────────────────────────────────────────────────

IMAGE := "ghcr.io/naveenraj-g/hms-server"
TAG   := "latest"

# Authenticate with ghcr.io (run once per machine — requires GITHUB_TOKEN env var)
# export GITHUB_TOKEN=<your PAT with write:packages scope>
vps-login:
    echo $GITHUB_TOKEN | docker login ghcr.io -u naveenraj-g --password-stdin

# Build the production image locally
vps-build:
    docker build -t {{IMAGE}}:{{TAG}} .

# Push the locally-built image to ghcr.io
vps-push:
    docker push {{IMAGE}}:{{TAG}}

# Build + push in one step
vps-release: vps-build vps-push

# Pull latest image and start the stack (app + postgres + redis)
vps-up:
    docker compose -f docker-compose.prod.yml pull
    docker compose -f docker-compose.prod.yml up -d

# Restart the app container only (after a new image push)
vps-redeploy:
    docker compose -f docker-compose.prod.yml pull api
    docker compose -f docker-compose.prod.yml up -d --no-deps api

# Stop the VPS stack
vps-down:
    docker compose -f docker-compose.prod.yml down

# Stream logs from all VPS services
vps-logs:
    docker compose -f docker-compose.prod.yml logs -f

# Stream logs from the app only
vps-logs-app:
    docker compose -f docker-compose.prod.yml logs -f api

# Seed all terminology data into the VPS database (one-shot, idempotent)
# Requires: ./terminology_data/ populated with source files on the VPS host
vps-seed:
    docker compose -f docker-compose.prod.yml run --rm fhir-seeder

# Seed the Kumaran clinic's value sets, lab definitions and prices (one-shot, idempotent).
# Run after vps-seed. Arguments go to the definitions seed: just vps-seed-kumaran --dry-run | --org <id> | --update
vps-seed-kumaran *ARGS:
    docker compose -f docker-compose.prod.yml run --rm fhir-seeder-kumaran {{ARGS}}

# Seed the client-given data (laboratory value sets, definitions and prices), kept apart from vps-seed-kumaran. Idempotent.
# Run after vps-seed. Arguments go to the definitions seed: just vps-seed-kumaran-client --dry-run | --org <id> | --update
vps-seed-kumaran-client *ARGS:
    docker compose -f docker-compose.prod.yml run --rm fhir-seeder-kumaran-client {{ARGS}}

# Remove the OLD Kumaran lab definitions (scans, sample types and medicines stay). Lists only, unless --yes. BACK UP FIRST.
vps-remove-old-lab *ARGS:
    docker compose -f docker-compose.prod.yml run --rm fhir-remove-old-lab {{ARGS}}

# Remove the OLD Kumaran medicines and their prices (the value set stays). Lists only, unless --yes. BACK UP FIRST.
vps-remove-old-medications *ARGS:
    docker compose -f docker-compose.prod.yml run --rm fhir-remove-old-medications {{ARGS}}

# Clear the clinical data, keep the master data and terminology. Dry run unless --yes. BACK UP FIRST.
# just vps-clinical-reset | just vps-clinical-reset --yes [--reset-ids] [--keep <table>]
vps-clinical-reset *ARGS:
    docker compose -f docker-compose.prod.yml run --rm fhir-clinical-reset {{ARGS}}

# ── Migrations ────────────────────────────────────────────────────────────────

# Apply all pending migrations
migrate:
    uv run alembic upgrade head

# Roll back the most recent migration
migrate-down:
    uv run alembic downgrade -1

# Show current migration state
migrate-status:
    uv run alembic current

# Show pending migrations
migrate-history:
    uv run alembic history --verbose

# Generate a new autogenerated migration (requires DB to be running)
# Usage: just migrate-generate "add_observation_table"
migrate-generate NAME:
    uv run alembic revision --autogenerate -m "{{NAME}}"

# Mark an existing DB as up-to-date without running migrations (use after first deploy)
migrate-stamp:
    uv run alembic stamp head
