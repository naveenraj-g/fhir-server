# Architecture

A narrative overview of how FHIR Server is put together. The rules for adding or changing resources are in [`CLAUDE.md`](CLAUDE.md).

---

## Overview

FHIR Server is a FHIR R4 REST API built with FastAPI and PostgreSQL. It serves 86 resource types, each speaking FHIR R4 JSON in and out. The generated OpenAPI spec is also consumed by a FastMCP server that exposes each endpoint as an AI-agent tool, so the API surface doubles as a machine-readable tool contract.

---

## Request Flow

```
Router → Service → Repository → ORM Model
```

- **Router** (`app/routers/<resource>/`) — reads the raw JSON body or search query string, checks the caller's permission, calls the service and returns a FHIR response.
- **Service** (`app/services/<resource>/`) — scopes the request to the caller's organization, validates the document and applies merge-patch.
- **Repository** (`app/repository/<resource>/`) — owns all database I/O, one session per operation.
- **Model** (`app/models/<resource>/`) — SQLAlchemy 2.0 async declarative models.

Layers are never skipped.

---

## Directory Layout

```
app/
├── auth/           # JWT verification (JWKS) and permission checks
├── core/           # config, database, logging, redis, cache, reference registry
├── di/             # dependency-injector container, modules, dependencies
├── models/         # SQLAlchemy models: one package per resource
├── schemas/        # Pydantic request and response models (generated from HL7's definitions)
├── fhir/           # search engine, validation, response mappers
├── repository/     # all DB I/O
├── services/       # validation and orchestration
├── routers/        # FastAPI route definitions
├── terminology/    # terminology service
├── middleware/     # request context, access log, rate limiting
└── errors/         # ApplicationError hierarchy → FHIR OperationOutcome

migrations/         # Alembic migrations
scripts/            # schema generators, HL7 audit, profile seeding
```

---

## Storage: the document plus a search index

Each resource has one main table holding the whole resource in a `content` JSONB column, plus columns and child tables for **only** the values a FHIR search parameter filters on.

- **Write:** the request body is validated as sent and stored in `content`; the resource's `_indexer.py` rebuilds the index from it.
- **Read:** `content` is served as stored, with `id` and `meta` added. Index tables are never read to build a response.
- **Add a field:** nothing to do unless a search parameter reads it.

---

## Search

`app/fhir/search/` is a resource-independent FHIR search engine. Each resource declares its parameters once in a `SearchRegistry` (`app/repository/<resource>/search.py`); that declaration drives parsing, SQL, sorting, `_include` / `_revinclude`, chaining, the OpenAPI parameter list and `GET /metadata`. Results are `searchset` Bundles.

---

## References

On every write, each relative reference (`Type/<id>`) to a resource type this server has must exist in the caller's organization, otherwise the write is rejected. Absolute URLs, logical references and types the server does not have are stored as sent.

---

## Validation

Requests pass typed Pydantic models and then a FHIR validator, selected by `fhir_validation.backend`:

- `native` — structural check against HL7's JSON schema, in process
- `java_validator` — the HL7 Java validator in a sidecar container, with profiles (base → country → organization) and terminology checks; optionally falls back to `native` when the sidecar is unavailable

---

## Multi-Tenancy and Authentication

Every API route needs a bearer JWT, verified against a JWKS endpoint (`PyJWT` + `PyJWKClient`). Resource routes also require a `resource:action` permission.

Every row belongs to a tenant taken from the token's `activeOrganizationId`. A request for another organization's resource returns 404, so existence is not revealed. Only `Patient` and `Practitioner` can additionally be linked to an individual user, and expose a `/me` route.

---

## Public vs. Internal IDs

| Column | Exposed via API? |
|---|---|
| `id` | Never — internal database primary key |
| `<resource>_id` | Yes — URLs, FHIR references (e.g. `"Patient/10001"`) and responses |

Each resource type draws `<resource>_id` from its own sequence, starting at a reserved 10,000 block (see `CLAUDE.md`).

---

## Dependency Injection

Each resource has a factory for its repository and service in `app/di/modules/<resource>.py`, an `@inject` function in `app/di/dependencies/<resource>.py`, and a registration in `app/di/container.py`.

---

## Error Handling

Errors are converted to a FHIR `OperationOutcome` by the handlers in `app/errors/handlers.py`.

---

## Data Stores

- **PostgreSQL 15** — primary datastore (SQLAlchemy 2.0 + asyncpg), schema managed with Alembic.
- **Redis 7** — caching and rate-limiting counters.
