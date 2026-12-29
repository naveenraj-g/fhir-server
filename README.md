# FHIR Server

A **FHIR R4** REST API built with FastAPI and PostgreSQL, serving 95 resource types with FHIR search.

Designed to serve as the backend for healthcare applications and as a tool source for AI agents via FastMCP dynamic tool generation.

---

## Features

- **FHIR R4 JSON** in and out, validated against the HL7 R4 specification
- **FHIR search** — modifiers, chaining, `_include` / `_revinclude`, `_sort`, searchset Bundles
- **JWT authentication** — JWKS-validated tokens with per-resource permission scopes
- **Multi-tenancy** — every row belongs to the organization in the caller's token
- **Reference checks** — a relative reference to a resource on this server must exist
- **Async throughout** — SQLAlchemy 2.0 async ORM with asyncpg
- **Rate limiting** — request-level middleware, backed by Redis or memory
- **Terminology service** — code systems, value sets and FHIR terminology operations
- **Health & readiness probes** — `/health` (liveness) and `/health/ready` (dependency checks)
- **OpenAPI** — Swagger UI, ReDoc and Scalar; consumed by FastMCP as an AI tool contract

---

## Tech Stack

| Concern | Library / Version |
|---|---|
| Web framework | FastAPI + Uvicorn |
| Database | PostgreSQL 15 (async via asyncpg) |
| ORM | SQLAlchemy 2.0+ (async declarative) |
| Migrations | Alembic |
| Auth | PyJWT + PyJWKClient (JWKS) |
| Caching / rate limiting | Redis 7 |
| DI container | dependency-injector |
| Config | pydantic-settings |
| Package manager | uv |
| Python | 3.12+ |

---

## API Endpoints

FHIR resource endpoints are mounted under `/api/fhir/v1` and require a valid JWT.

| Area | Resources |
|---|---|
| People and organizations | Patient, Practitioner, PractitionerRole, RelatedPerson, Organization, Location, HealthcareService, Endpoint, Device, Group, CareTeam |
| Scheduling and visits | Schedule, Slot, Appointment, AppointmentResponse, Encounter, EpisodeOfCare |
| Clinical | AllergyIntolerance, Condition, Procedure, Observation, DiagnosticReport, Specimen, FamilyMemberHistory, ClinicalImpression, DetectedIssue, RiskAssessment, Flag, Goal, CarePlan, ServiceRequest |
| Medications and immunization | Medication, MedicationKnowledge, MedicationRequest, MedicationDispense, MedicationAdministration, MedicationStatement, Immunization, ImmunizationEvaluation, ImmunizationRecommendation, Substance |
| Documents, forms and messages | DocumentReference, Questionnaire, QuestionnaireResponse, Communication, CommunicationRequest, Consent, Task, Provenance, Composition, List, AuditEvent, Coverage, CoverageEligibilityRequest, CoverageEligibilityResponse, Claim, ClaimResponse, Account, ChargeItem, ChargeItemDefinition, Invoice, ExplanationOfBenefit, InsurancePlan, PaymentNotice, PaymentReconciliation, ImagingStudy, Media, DeviceRequest, DeviceUseStatement, DeviceMetric, DeviceDefinition, NutritionOrder, RequestGroup, SupplyRequest, SupplyDelivery, AdverseEvent, VisionPrescription, BodyStructure, Person, OrganizationAffiliation, Library, ResearchStudy, ResearchSubject, Subscription, MessageHeader, DocumentManifest, Contract, Linkage, Basic |
| Definitions and measures | ActivityDefinition, PlanDefinition, ObservationDefinition, SpecimenDefinition, Measure, MeasureReport |

Each resource supports `POST /`, `GET /` (search), `POST /_search`, `GET /{id}`, `PATCH /{id}` and `DELETE /{id}` (AuditEvent is append-only: no `PATCH` or `DELETE`). Patient and Practitioner also have `GET /me` and a user link at `/{id}/user`.

**Only the resources listed in `routes.enabled` in `configs/config.yaml` are served.** `GET /api/fhir/v1/metadata` describes the search parameters.

Documentation is at `/docs` when the server is running.

---

## Project Structure

```
app/
├── auth/           # JWT validation and permission checks
├── core/           # config, database, Redis, cache, logging
├── di/             # dependency injection
├── models/         # SQLAlchemy models, one package per resource
├── schemas/        # Pydantic request and response models (generated)
├── fhir/           # search engine, validation, response mappers
├── repository/     # all database I/O
├── services/       # validation and orchestration
├── routers/        # FastAPI route definitions
├── terminology/    # terminology service
├── middleware/     # request context, access log, rate limiting
└── errors/         # error hierarchy, FHIR OperationOutcome handlers

configs/            # application settings (config.yaml, cache.yaml)
migrations/         # Alembic migrations
```

---

## Prerequisites

- Python 3.12+
- PostgreSQL 15
- Redis 7
- [uv](https://github.com/astral-sh/uv) package manager

---

## Local Setup (Without Docker)

### 1. Install uv

```bash
pip install uv
```

### 2. Install dependencies

```bash
uv sync
```

### 3. Start Postgres + Redis

If you don't already have PostgreSQL and Redis running locally, bring up the development services (PostgreSQL, Redis and the FHIR validator) in Docker:

```bash
docker compose -f docker-compose.dev.yml up -d
```

By default this exposes Postgres on `localhost:5432` (`POSTGRES_PORT`), Redis on `localhost:6379` (`REDIS_PORT`) and the validator on `localhost:4567` (`FHIR_VALIDATOR_PORT`).

### 4. Configure environment

```bash
cp .env.example .env
```

Edit `.env` with your values (see [Environment Variables](#environment-variables)). Application settings such as enabled routes and the validator are in `configs/config.yaml`.

### 5. Run database migrations

```bash
uv run alembic upgrade head
```

To validate against the configured country profile, seed the profiles once (needs [`just`](https://github.com/casey/just)):

```bash
just fhir-profile-seed-all
```

### 6. Start the development server

```bash
uv run fastapi dev app/main.py
```

The API is available at `http://localhost:8000`.
Interactive docs: `http://localhost:8000/docs`.

---

## Docker Setup

The Docker Compose stack includes the API server, PostgreSQL 15, Redis 7 and the FHIR validator. `docker-compose.yml` builds the images locally; `docker-compose.prod.yml` pulls the API image from the container registry. The API container applies migrations when it starts.

### Start all services

```bash
docker compose up
```

### Start in background

```bash
docker compose up -d
```

### Stop and remove containers

```bash
docker compose down
```

> The `.env` file is **not** baked into the image. Docker injects variables at runtime via `env_file`, keeping secrets out of the image layer.

---

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `FHIR_DATABASE_URL` | Yes | Async PostgreSQL URL — `postgresql+asyncpg://user:pass@host/db` |
| `REDIS_URL` | Yes | Redis connection URL — `redis://localhost:6379` |
| `IAM_ISSUER` | Yes | JWT issuer URL for token validation |
| `IAM_JWKS_URL` | Yes | JWKS endpoint for public key discovery |
| `ENVIRONMENT` | No | `development` (default) or `production` |
| `POSTGRES_USER` | Docker only | PostgreSQL username for the `db` service |
| `POSTGRES_PASSWORD` | Docker only | PostgreSQL password for the `db` service |
| `POSTGRES_DB` | Docker only | Database name for the `db` service |

---

## Database Migrations

Migrations are managed with Alembic.

```bash
# Apply all pending migrations
uv run alembic upgrade head

# Roll back one migration
uv run alembic downgrade -1

# Generate a new migration from model changes
uv run alembic revision --autogenerate -m "description"

# Show current migration state
uv run alembic current
```

> **Note:** Always review a generated migration before applying it, especially PostgreSQL enum types — see `CLAUDE.md`. Several migrations are one-way (no downgrade), so back up before upgrading a database with data.

---

## Responses and Search

FHIR resource routes always answer in FHIR R4 JSON (`application/fhir+json`). A search returns a `searchset` Bundle:

```json
{
  "resourceType": "Bundle",
  "type": "searchset",
  "total": 42,
  "link": [{ "relation": "self", "url": "..." }],
  "entry": [{ "resource": { "resourceType": "Patient", "id": "10001" } }]
}
```

Page with `_count` and `_offset`. Example: `GET /api/fhir/v1/patients?family=smith&_count=20`.

---

## Health Probes

| Endpoint | Auth | Description |
|---|---|---|
| `GET /health` | None | Liveness — returns `200` if the process is running |
| `GET /health/ready` | None | Readiness — returns `200` if PostgreSQL and Redis (when enabled) are reachable, `503` otherwise |

---

## Production Deployment (VPS)

### 1. Install Docker

```bash
sudo apt update && sudo apt install docker.io docker-compose-plugin -y
```

### 2. Clone the repository

```bash
git clone <your-repo-url>
cd fhir-server
```

### 3. Configure environment

```bash
cp .env.example .env
# edit .env with production values
```

### 4. Start in background

```bash
docker compose -f docker-compose.prod.yml up -d
```

The API will be available at `http://your-vps-ip:8000`.

---

## Dependency Management

```bash
# Add a package
uv add <package>

# Remove a package
uv remove <package>

# Sync dependencies from lockfile
uv sync
```

---

## Contributing

Contributions are welcome! See [`CONTRIBUTING.md`](CONTRIBUTING.md) for how to set up a local environment, run tests, and submit a pull request. This project follows the [Contributor Covenant Code of Conduct](CODE_OF_CONDUCT.md).

For a deeper look at how the system is structured, see [`ARCHITECTURE.md`](ARCHITECTURE.md).

The agent and contributor rules are in [`CLAUDE.md`](CLAUDE.md).

To report a security vulnerability, see [`SECURITY.md`](SECURITY.md) — please don't open a public issue for security reports.
