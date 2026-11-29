# Sections removed from CLAUDE.md

Text that described the old fully-normalized model, kept for reference. **None of it is current**;
the current rules are in `CLAUDE.md`.

## Project Overview

FHIR R4-compliant REST API server built with FastAPI + PostgreSQL. Every endpoint supports dual-format responses: full FHIR R4 JSON (`application/fhir+json`) and simplified snake_case JSON (`application/json`), selected via the `Accept` header.

This is a pure CRUD core with no authentication of its own — it is never exposed directly to clients. A GraphQL gateway sits in front of it as the only externally-facing surface; the gateway validates JWTs and forwards `user_id`/`org_id`/`created_by`/`updated_by` explicitly as request fields. See "Multi-Tenancy & Ownership" below.

| Auth | Every currently-built FHIR resource (Organization, Location, HealthcareService, Practitioner, PractitionerRole, Schedule, Slot, Appointment, AppointmentResponse, Encounter, Questionnaire, QuestionnaireResponse, ServiceRequest, MedicationRequest, Observation, DiagnosticReport, Patient, Condition, AllergyIntolerance) validates JWTs directly via `app/auth/` (`pyjwt` + JWKS), with flat RBAC scopes (see Multi-Tenancy & Ownership) — there's no resource left on the old gateway-trusted pattern. `user_id` exists exclusively on `Patient` and `Practitioner` (scoped to individual end-users; `/me` route); all other resources have NO `user_id` — see Standard Columns |

| Auth | WARN on 401/403 + reason (`auth.failed`, `auth.permission_denied`); INFO on JWKS fetch | — | decoded claims | raw JWT |

## Directory Layout

```
app/
├── core/           # config, database, logging, redis, content_negotiation, schema_utils
├── deps/           # resolve_<resource>() — load-by-public-ID-or-404, used as Depends(resolve_<resource>)
├── di/             # container.py, modules/<resource>.py, dependencies/<resource>.py
├── models/         # SQLAlchemy ORM — one package per resource + shared enums.py
├── fhir/mappers/   # per-resource packages: fhir.py (camelCase) + plain.py (snake_case) + __init__.py
│                   # fhir/datatypes.py — shared helpers (fhir_human_name, fhir_identifier, plain_name, etc.)
├── repository/     # <resource>_repository.py — all DB I/O
├── services/       # <resource>_service.py — thin orchestration
├── routers/        # <resource>.py + __init__.py (mounts all routers)
├── schemas/        # <resource>/{input,response}/core.py (generated, thin), fhir_resources/ (whole R4 resource), fhir_datatypes/ (R4 datatypes), common/ (searchset Bundle wrapper)
└── errors/         # ApplicationError hierarchy, handlers → FHIR OperationOutcome
```

## Layered Architecture

```
Router → Service → Repository → ORM Model
```

- **Router**: validates body (Pydantic), reads `user_id`/`org_id`/`created_by` straight off the validated payload, calls service, calls `format_response()`
- **Service**: thin orchestration, hosts `_to_fhir()` / `_to_plain()` wrappers
- **Repository**: all DB I/O, session-per-operation, `_with_relationships()`, `_apply_list_filters()`
- **Model**: declarative async SQLAlchemy, internal `id` PK + public sequence-based `<resource>_id`

## Multi-Tenancy & Ownership

**As of this writing, every FHIR resource currently built in this codebase validates JWTs directly and enforces RBAC — there is no more "default/gateway-trusted" resource left.** This wasn't true historically (see "History" below) and may not stay true forever if a new resource is deliberately built against the plain pattern again, so don't assume it without checking `app/routers/<resource>/core.py` for `require_permission(...)` — but today, every one of: Organization, Location, HealthcareService, Practitioner, PractitionerRole, Schedule, Slot, Appointment, AppointmentResponse, Encounter, Questionnaire, QuestionnaireResponse, ServiceRequest, MedicationRequest, Observation, DiagnosticReport, Patient, Condition, Specimen, DocumentReference, CarePlan, CareTeam, EpisodeOfCare, ObservationDefinition, ActivityDefinition, PlanDefinition, Procedure, Group, Consent, Goal, CommunicationRequest, Communication, AllergyIntolerance, FamilyMemberHistory, MedicationStatement, Immunization, ImmunizationRecommendation, RiskAssessment, ClinicalImpression, DetectedIssue, SpecimenDefinition, Measure, MeasureReport, MedicationAdministration, MedicationDispense, MedicationKnowledge, ImmunizationEvaluation, EpisodeOfCare, DocumentReference, QuestionnaireResponse, Questionnaire, and MedicationStatement (`app/auth/` — JWKS-based verification via `pyjwt`'s `PyJWKClient`, flat `resource:action` RBAC scopes read off the JWT's `permissions` claim) follows the exact shape below.

For every one of the resources above:
- `created_by`/`updated_by` come from the verified JWT's `sub` (`actor.sub`); `org_id` comes from the verified JWT's `activeOrganizationId` (`actor.org_id`) — **neither is a request body field**. `<Resource>CreateSchema`/`PatchSchema` (and every sub-resource Create/Patch schema that predates its own resource's rollout) don't accept them at all — the request schema is generated from HL7's definition (`extra="ignore"`), so such a key is ignored by Pydantic and rejected by the base R4 validator as a non-FHIR element.
- **No org-less/super-admin bypass**: a token with no `activeOrganizationId` claim is rejected outright (403) — every operation requires an org-scoped actor. `create`/`create_full` reject a missing `actor.org_id`; `patch`/`patch_full`/`delete`/every sub-resource method 404 (never 403, to avoid leaking whether the resource exists in another org) if the caller's org doesn't match the target's stored `org_id` — enforced via a shared `get_<resource>_scoped()` helper on each service's core mixin plus a `<resource>_belongs_to_org()` repository check.
- `user_id` is a separate, independent axis from this rollout: **`Patient` and `Practitioner` are the ONLY resources that have a `user_id` column and schema field** (neither takes it as a body field — it is set through the permission-gated `PUT /practitioners/{id}/user` / `PUT /patients/{id}/user`, and for Patient also at create time with `?link_me=true`; see "Medplum-style storage"; both expose a `/me` route scoped to `user_id`). All other resources have **no `user_id` column or field at all** — dropped entirely end-to-end as shared tenant-level entities scoped strictly by `org_id` (see Standard Columns).
- No `resolve_<resource>()` dependency exists for any of these — routes call `require_permission("<resource>", "<action>")` directly and the service layer does the org-scoping itself.

**⚠️ A bearer JWT is required on literally every `/api/fhir/v1` route, regardless of resource.** `app/main.py`'s `mount_routers()` wires `dependencies=[Depends(get_current_user), Depends(log_route_entry)]` onto the *entire* `api_router` every mounted resource shares — `get_current_user` (JWKS signature/`iss`/`aud`/`exp` verification, see `app/auth/dependencies.py`) runs once for every request regardless of which resource it's for; `require_permission(...)` on top of that is what's resource-specific. A *future* plain-pattern resource (if one is ever deliberately built that way again — see the note in `docs/legacy/resource-auth-rollout.md` that this is now opt-out, not opt-in) would still 401 on a missing/invalid/expired token even with no `require_permission` of its own.

### History (for context only — not the current state)

This section used to describe a "default (gateway-trusted) pattern" where most resources had no RBAC of their own and the GraphQL gateway forwarded `user_id`/`org_id`/`created_by`/`updated_by` as plain, trusted request fields, with a shrinking list of named exceptions that validated JWTs directly. That list grew one resource at a time (Patient/Practitioner/Organization first, then eight more, then Questionnaire converted after being built the other way, then finally all five remaining resources — QuestionnaireResponse/ServiceRequest/MedicationRequest/Observation/DiagnosticReport — in one pass) until it covered every resource that exists. Rather than let this section keep growing a parallel "exceptions" list that drifts the moment a new resource is added, it's now written as the single current rule above. If a new resource is ever added and genuinely should use the old plain pattern, say so explicitly here when it happens — don't silently reintroduce the two-pattern split without updating this section.

- `resolve_<resource>()` deps (`app/deps/<resource>_deps.py`) only exist for resources with **no** RBAC of their own — load by public ID, raise 404 if missing, no ownership check. None of the sixteen resources above have one anymore; this pattern is dormant until a future resource deliberately opts back into it.
- Keeping `user_id`/`org_id` on a resource (where both still exist) is deliberate: it gives the GraphQL gateway one uniform scoping contract, with no joins, and it's the only mechanism that works for resources with no patient/subject link at all (Encounter — whose `subject` may be a Group, not a Patient — etc.).

## Content Negotiation

`format_response()` / `format_paginated_response()` in `app/core/content_negotiation.py` dispatch on `Accept` header:
- `application/fhir+json` → FHIR R4 camelCase dict / Bundle
- `application/json` (or absent) → snake_case dict / `{total, limit, offset, data[]}`

## OpenAPI Spec = MCP Contract

The emitted OpenAPI spec is consumed by a FastMCP server that exposes every endpoint as an AI tool. **Drift breaks MCP callers silently.**

Rules:
- Every DB field must appear in the response schema
- Every accepted input field must appear in the create/patch schema
- Both `application/json` and `application/fhir+json` content types must be complete
- `inline_schema()` constants auto-update on import — verify at `/openapi.json` after changes
- Route/field summary strings matter — MCP uses them to explain tools to AI
- `app.main`'s OpenAPI hook documents what FastAPI can't infer: request bodies list `application/fhir+json` (and `application/merge-patch+json` for PATCH) besides `application/json`, and every non-probe route lists 401 and 403. `tests/unit/test_openapi_spec.py` guards the rest: every resource schema equals HL7's element for element (presence, cardinality, descriptions, required), every operation has an id/summary/description/tag, every parameter a description, no dangling `$ref`.

## Full-Flow Checklist (Field Change)

**Content-based resources (Organization, Location, Practitioner, ...):** a field that no search parameter uses needs **no change at all** — it is already stored in `content`; only the `*CreateSchema`/`*PatchSchema`/`FHIR*Schema` OpenAPI models may want it documented. A new *searchable* field: add the index column/table, populate it in `_indexer.py`, backfill it from `content` in a migration, add the `SearchParam`.

**Normalized resources only** — when adding, renaming, or removing any field, walk every layer:

1. **ORM Model** — add/change Column, generate + apply Alembic migration
2. **CreateSchema** — add field + example value (include `user_id`/`org_id` in example)
3. **PatchSchema** — add field (all optional; skip immutable fields)
4. **Repository `create()`** — pass field to ORM constructor
5. **Repository `patch()`** — apply field when present in `model_dump(exclude_unset=True)`
6. **FHIR Mapper** — `to_fhir_*`: add camelCase key; `to_plain_*`: add snake_case key
7. **`payload.py`** *(normalized resources only — **not Organization or Location**, which have no per-field mapping at all; see "Medplum-style storage" below)* — add the same camelCase key to both `payload_to_fhir_<resource>()` (CREATE) and `patch_fragment_to_fhir_<resource>()` (PATCH, plus its field-group membership set if the new field is part of a flattened group) — see "Base R4 Validation" below. Easy to forget since it's a third, parallel copy of the same shape `to_fhir_*` already has — forgetting it means the new field is silently never validated pre-write.
8. **FHIR Response Schema** — add to both `FHIRXxxSchema` and `PlainXxxResponse`
9. **Verify `/openapi.json`** — field must appear in request body and both response content types

Removing a field: same order in reverse (mapper → schemas → repo → model).

## OpenAPI Response Schema Pattern

```python
# Module-level constants (computed once at import)
_SINGLE_200 = {200: {"content": {
    "application/json": {"schema": inline_schema(PlainXxxResponse.model_json_schema())},
    "application/fhir+json": {"schema": inline_schema(FHIRXxxSchema.model_json_schema())},
}}}
_SINGLE_201 = {201: _SINGLE_200[200]}
_LIST_200   = {200: {"content": {
    "application/json": {"schema": inline_schema(PaginatedXxxResponse.model_json_schema())},
    "application/fhir+json": {"schema": inline_schema(FHIRXxxBundle.model_json_schema())},
}}}
```

Never use `response_model=` — always inline `responses=` with `inline_schema()`.

## Repository Conventions

- **Session-per-operation**: `async with self.session_factory() as session:` in every method
- **Eager-load always**: wrap every query with `_with_relationships(stmt)` using `selectinload` for each relationship; never lazy-load in async context
- **Filter helper**: `_apply_list_filters(stmt, user_id, org_id, ...)` — conditional WHERE clauses; reused by both `list()` and `get_me()` (latter always has `user_id`/`org_id` set)
- **Count + rows in one session**: run count query and data query in the same `async with` block

## FHIR Mapper Pattern

Each resource gets a **package** at `app/fhir/mappers/<resource>/`:

| File | Purpose |
|---|---|
| `fhir.py` | Per-child-model FHIR builder functions + `to_fhir_<resource>()` orchestrator |
| `plain.py` | Per-child-model plain/snake_case builder functions + `to_plain_<resource>()` orchestrator |
| `__init__.py` | Re-exports all public functions from both files |

**Shared standard-type helpers** live in `app/fhir/datatypes.py` and are imported by both `fhir.py` and the router:
- FHIR: `fhir_human_name`, `fhir_identifier`, `fhir_telecom`, `fhir_address`, `fhir_photo`, `fhir_communication`, `fhir_enum`, `fhir_split`
- Plain: `plain_name`, `plain_identifier`, `plain_telecom`, `plain_address`, `plain_photo`, `plain_communication`

**Resource-specific child-model helpers** are defined in `fhir.py`/`plain.py` (e.g. `fhir_contact`, `plain_qualification`) and exported from `__init__.py`. Sub-resource GET routes in the router **import and reuse** these same functions — zero inline dicts in either the mapper orchestrators or the router.

Rules:
- `to_fhir_<resource>`: `"id": str(model.<resource>_id)`, strip `None` at end with dict comprehension
- `to_plain_<resource>`: `"id": model.<resource>_id` as int
- References: stored as `(subject_type: Enum, subject_id: int)` → output as `"Patient/10001"` string via `fhir_enum()`
- `fhir_enum(v)` handles both SQLAlchemy Enum objects and plain strings transparently

### Base R4 Validation — mandatory for every resource

Every resource's `create_<resource>()`/`patch_<resource>()` service methods validate the request **before** writing to the DB — not just Pydantic's own field-level checks, but the *real* FHIR R4 structure (via `app.fhir.validation.validate_resource()`, see below). This is mandatory, not opportunistic — Organization, Location, HealthcareService, and Practitioner all do it; a new resource's `/new-fhir-resource` build is not complete without it.

**`payload.py` — the third mapper file.** `app/fhir/mappers/<resource>/` gets a third file alongside `fhir.py`/`plain.py`:

| File | Purpose |
|---|---|
| `fhir.py` | ORM model (post-insert) → FHIR camelCase dict, for GET responses |
| `plain.py` | ORM model (post-insert) → plain snake_case dict, for GET responses |
| `payload.py` | **Validated Pydantic input schema** (pre-insert) → FHIR camelCase dict, for pre-write validation |

`payload.py` is `fhir.py`'s mirror image, written field-for-field parallel to it — same CodeableConcept/coding-list/ContactPoint/Address builders, same flattened-Reference pattern — but reading off `<Resource>CreateSchema`/`<Resource>PatchSchema` instead of the ORM model. The two can't fully share code: a Reference field on the input schema only has the raw `{prefix}` string the caller submitted (no resolved `{prefix}_type`/`{prefix}_id` — that only exists after `RESOURCE_REGISTRY`'s existence check at write time), so `payload.py`'s own `_reference_from_payload(obj, prefix)` reads `getattr(obj, prefix)` directly rather than `{prefix}_type`/`{prefix}_id`.

It exports two orchestrators:
- `payload_to_fhir_<resource>(create_schema) -> dict` — full-resource conversion for CREATE; every field is considered present (a create payload is the resource's entire initial state).
- `patch_fragment_to_fhir_<resource>(patch_schema) -> tuple[dict, set[str]]` — tri-state conversion for PATCH, using `payload.model_fields_set` (the same source of truth the repository's own `model_dump(exclude_unset=True)` uses): returns only the FHIR keys the request actually touched, plus that same key set. A touched key absent from the fragment means "clear it" (an explicit null, or an empty-list sub-resource replacement); an untouched key means "leave it alone."

**`merge_patch_fragment(existing, fragment, touched)`** (`app.fhir.datatypes` — shared, not per-resource: it has zero resource-specific logic) shallow-merges a patch fragment onto the resource's current full FHIR representation (`to_fhir_<resource>(existing_row)`): drops every touched key from `existing` first, then overlays `fragment` on top. This is what makes PATCH validation possible at all — a partial payload can't be meaningfully validated on its own, so the service builds "what the resource would look like after this patch" and validates *that*.

**Service wiring** — every `create_<resource>()`/`patch_<resource>()` does this (see `app/services/organization/core.py` for the original, or any of the other three for the identical copy):

```python
# create_<resource>()
await self._validate_base_r4(payload_to_fhir_<resource>(payload), org_id)
<resource> = await self.repository.create_full(payload, org_id, created_by)

# patch_<resource>() — needs the current full row, not just an existence check
existing = await self.repository.get_by_<resource>_id_in_org(<resource>_id, org_id)
if not existing: raise NotFoundError(...)
fragment, touched = patch_fragment_to_fhir_<resource>(payload)
merged = merge_patch_fragment(to_fhir_<resource>(existing), fragment, touched)
await self._validate_base_r4(merged, org_id)
updated = await self.repository.patch_full(<resource>_id, payload, updated_by)
```

Each service also has its own `_validate_base_r4` static method — a thin, identical-everywhere wrapper (just the resource-type string literal changes):

```python
@staticmethod
async def _validate_base_r4(fhir_resource: dict, org_id: str | None = None) -> None:
    errors = await validate_resource("<Resource>", fhir_resource, org_id=org_id)
    if errors:
        logger.warning("<Resource> failed base R4 validation", extra={"event": "<resource>.base_r4_invalid", "errors": errors})
        raise FhirValidationError(errors)
```

`validate_resource()` (`app/fhir/validation/dispatch.py`) is already fully resource-agnostic — it takes `resource_type` as a plain string and dispatches to whichever backend `settings.fhir_validation.backend` selects (`native`: this project's own structural JSON-Schema check against HL7's published `fhir.schema.json`, no profile concept; `java_validator`: the HL7 Java validator sidecar, which also walks the base → country → organization profile chain and enforces real terminology bindings) — nothing resource-specific needs to be built there. It also runs every `fhir_resource` dict through `jsonable_encoder()` before validating, since a payload mapper's output can carry `Decimal`/`date`/`Enum` values a persisted ORM row never would (e.g. `Location.position`'s `Decimal` longitude/latitude) — this keeps "what gets validated" and "what gets shipped" (`format_response()` applies the same encoder) from ever drifting apart, and avoids the java_validator sidecar's own httpx POST choking on a type `json.dumps` was never going to accept.

**⚠️ Known `java_validator` gotcha — don't pick test fixture codes that trigger a live terminology lookup.** Some CodeableConcept/Coding fields carry a real HL7 binding that makes the sidecar attempt to verify the code against an *external* ValueSet — e.g. any `Coding.system = "urn:ietf:bcp:47"` (language codes) triggers a check against the full "All Languages" ValueSet (`http://hl7.org/fhir/ValueSet/languages`), and `Attachment.contentType` is checked against the full IANA MimeType ValueSet via a remote `tx.fhir.org` cache lookup. In a sandboxed/offline dev environment these can hang for minutes (confirmed via the sidecar's own container logs: `Operation took too long - longer than 60000ms ... codeInValueSet: urn:ietf:bcp:47#en`, 180s+) instead of failing fast. **When writing a test fixture:** omit `system`/`contentType` on fields like these (they're legitimately optional per spec) rather than supplying a real-world value, unless you specifically intend to test that lookup. `http://example.org/*` systems are a separate, *fast*-reject gotcha (the sidecar explicitly blocks example-domain URLs with a quick "Example URLs are not allowed in this context" error) — use this project's own `https://fhir-server.dev/fhir/identifier-system/<name>` convention instead.

## Standard Columns

Every resource row: `id` (PK), `<resource>_id` (sequence), `org_id`, `created_at`, `updated_at`, `created_by`, `updated_by`. **`Patient` and `Practitioner` are the ONLY two resources that have a `user_id` column** (scoped to an individual end-user, exposing `/me`). All other resources have NO `user_id` column or schema field at all — dropped end-to-end (model, migration, schemas, mapper, repository/service/router) as tenant-level entities scoped strictly by `org_id`.

Every `id` and every sub-resource table's `id` is **`BigInteger`**, as is every `<resource>_id` sequence column, every sub-resource FK back to its parent, and every flattened cross-resource reference `_id`. `org_id`/`user_id` are `String` tenant fields and are not part of that rule.
- `created_by` / `updated_by` — come from the verified JWT's `sub` for every currently-built resource (see Multi-Tenancy & Ownership) — never a plain gateway-forwarded input field anymore for any of them
- `org_id` is a **tenant/ownership field**, not a reference to the FHIR Organization resource — it comes from the verified JWT's `activeOrganizationId` for every currently-built resource (see Multi-Tenancy & Ownership), never a client-suppliable field. `user_id` is a separate, independent axis: exclusively present as a gateway-forwarded field on **`Patient`** and **`Practitioner`** (which also expose `/me`); absent entirely on all other resources. (Note: on the Organization resource itself, this `org_id` tenant-scoping column is a distinct concept from the Organization *entity* being represented by the row — see `OrganizationCreateSchema`'s docstring.)

## Paginated Response

Plain JSON list:
```json
{ "total": 150, "limit": 50, "offset": 0, "data": [...] }
```
FHIR Bundle (`Accept: application/fhir+json`):
```json
{ "resourceType": "Bundle", "type": "searchset", "total": 150, "entry": [{"resource": {...}}] }
```
Pagination params: `limit: int = Query(50, ge=1, le=200)`, `offset: int = Query(0, ge=0)`.

## `/me` Route

Scopes list to the authenticated user's `sub` + `activeOrganizationId`. Supports same filters as `GET /`. **Declare `/me` before `/{id}`** in the router file — order matters in FastAPI.

**Routes — explicit, one per handler.** Every one of the 111 handlers across the eight resources carries its own `logger.info(...)` with `event: "route.<operation_id>"` plus its path identifiers. Written out in the handler body, not injected — you can see it when you open the file. Write handlers additionally call `log_payload(...)` right before the service call.

**Services + repositories — `@trace_methods`.** The class decorator in `app/core/logging.py` makes every public async method announce itself: **one INFO line naming the call** (`PatientService.list_patients` — `component` + `method`, nothing else), and at DEBUG the same line carrying `call_args` plus a completion line with `duration_ms`/result. Applied to the eight composed classes in `app/services/<res>/__init__.py` and `app/repository/<res>/__init__.py`; it walks the whole MRO, so methods on the per-sub-resource mixins are covered automatically and **a new mixin method needs no logging code of its own**. Underscore-prefixed methods (`_to_fhir`, `_apply_list_filters`) are skipped deliberately — they run per row and would bury the flow. At INFO the wrapper does one `isEnabledFor` check and calls straight through.

**Plus** `log_route_entry` in `app/main.py`, a router-level dependency that adds a DEBUG line with full path/query params for every mounted resource — including the ~29 that have no per-handler logging of their own.

Currently instrumented end-to-end: **Organization, Location, HealthcareService, Practitioner, PractitionerRole, Schedule, Slot, Appointment, AppointmentResponse, Encounter, Questionnaire, QuestionnaireResponse, ServiceRequest, MedicationRequest, Observation, DiagnosticReport** — all 162 routes (explicit per-handler `logger.info`), all 164 service methods and all 188 repository methods (`@trace_methods`). This is every currently-built FHIR resource — logging instrumentation has nothing to do with the auth-rollout status of a resource (see "Adding a New FHIR Resource" below); it just happens that both have now reached full coverage independently. The ~19 other resources with no flow trace are infra/not-yet-built — add it to a new one by applying `@trace_methods` to its service/repository classes.

## FHIR DB Model Design

New resources: use the `/fhir-db-model` skill (`.claude/commands/fhir-db-model.md`) — Medplum-style: store the whole resource in `content`, index only what a search parameter filters on. Its rules apply to every resource built per `/new-fhir-resource`.

**Everything under "Key invariants" below describes the older fully-normalized model** (no resource uses it any more, since all 52 are rebuilt; full rules in `docs/legacy/fhir-db-model-normalized.md`). For a content-based resource, only these carry over: R4 only (never R5 URLs); `CodeableReference` doesn't exist in R4; **a reference's resolved type (`{prefix}_type`) is always a plain string column, never a Postgres enum** (the per-field and shared `*_reference_type` enums such as `organization_reference_type` survive only for resources that have not been rebuilt yet; every rebuilt resource, including Organization, Location, Endpoint, HealthcareService, Patient, PractitionerRole and Slot, uses strings, and the allowed target types of an element live in code, not in the database); other shared PG enum types (`address_use`, `identifier_use`, `administrative_gender`) are always `create_type=False`; the same `postgresql.ENUM(..., create_type=False)` object is referenced by every `op.create_table` using the type; references store the **public** id with no FK; no DB constraints beyond what R4 itself requires; every `id`/FK is `BigInteger`.

**Key invariants:**
- R4 only — never `https://www.hl7.org/fhir/<resource>.html` (that's R5)
- `CodeableReference` does not exist in R4
- `organization_reference_type` PG type is shared — always `create_type=False`, never create/drop it again
- `encounter_reference_type` PG type is shared — always `create_type=False`, never create/drop it again
- **Two reference conventions exist — check which one the resource follows before touching a `_id` column.**
  - *Flattened reference (Patient, Practitioner, Organization, Location, HealthcareService, PractitionerRole, Schedule, Slot, Appointment, AppointmentResponse, Encounter, Questionnaire, QuestionnaireResponse, ServiceRequest, MedicationRequest, Observation, DiagnosticReport — the reworked resources, and the one to use for new work):* **four** columns, not three — `{prefix}_reference` (String, the raw literal string exactly as received: relative or an absolute URL to another system entirely, kept regardless of whether it resolves locally) + `{prefix}_type` + `{prefix}_id` + `{prefix}_display`, where `{prefix}_id` stores the **public sequence ID**, not the internal PK, and only when `{prefix}_reference` actually resolves to a local row. There is deliberately **no `ForeignKey` and no relationship** — the target table varies per row by `{prefix}_type`, so a real FK is impossible. Existence is checked at write time by `ensure_resource_exists()` (`app/core/reference_resolver.py`), which matches on `model.<resource>_id`; the target type must be registered in `RESOURCE_REGISTRY` or the check fails closed and rejects every reference. The mapper emits `f"{type}/{id}"` directly off `{prefix}_type`/`{prefix}_id` — `{prefix}_reference` exists purely to preserve an external absolute URL that `{prefix}_id` can never resolve to, and is easy to drop by mistake since the mapper never reads it (confirmed widespread on a full audit: every flattened Reference field on Location, HealthcareService, PractitionerRole, Schedule, and Slot shipped without it — `managingOrganization`/`partOf`/`identifier.assigner`/`endpoint`/`providedBy`/`location`/`coverageArea`/`practitioner`/`organization`/`healthcareService`/`actor`/`schedule`, all fixed. Organization and Practitioner already had it right everywhere). Pair it with the `{prefix}_identifier_*` logical-reference fallback for targets that aren't resources in this system.
  - *Legacy single-target reference (most of the other ~24 resources):* a real `ForeignKey("resource.id")` storing the **internal `resource.id` PK**, with `index=True` and a `lazy="selectin"` relationship; the mapper reads the public ID back through that relationship.

  These are not interchangeable: `task.location_id` is a real FK holding an internal PK, while `location.part_of_id` holds a public `location_id` with no FK at all.
- **Nullability must match the real FHIR cardinality** — `nullable=False` only when a field's spec cardinality minimum is `1`. Never invent a stricter-than-spec `NOT NULL` for a sub-field that's `0..1` on its own datatype (e.g. `Address.city`/`state`/`postalCode`/`country`, or `Identifier.system`/`.value`) just because the parent field embedding it usually carries a value, and don't upgrade a genuinely `0..1` top-level field (e.g. a status/mode/name/active-shaped code, string, or boolean) to `NOT NULL` because it reads as "obviously always present." A full audit against freshly-fetched R4 spec pages found this on `Identifier.value` on five of seven already-built resources (Location, HealthcareService, PractitionerRole, Schedule, Slot — Organization/Practitioner already had it right), plus `Location.status`/`.name`/`.mode`, `HealthcareService.active`/`.name`, and `Schedule.active`. All fixed. See `/fhir-db-model`'s nullability rule and its `Identifier` section.
- **Every Address/ContactPoint/Coding embed uses its shared `Fhir*Mixin`** (`app/models/shared/`), even when it's the only datatype group on that table with no prefix collision to avoid — never hand-declare the same columns again just because there's nothing to prefix against (confirmed shipped wrong once already on Location's `address`, which is also how its `line` ended up as comma-separated `Text` instead of the mixin's `ARRAY(String)`). See `/fhir-db-model` Step 5.
- **DB `CheckConstraint`s are otherwise avoided** — every R4 structural rule is enforced by the FHIR validator layer instead, including ones that technically could be a single-table `CHECK` (see `OrganizationModel`'s docstring, `app/models/organization/core.py`) — **except** for sibling columns that are jointly `1..1` *within* an already-`0..1` BackboneElement on the same row (e.g. `Location.position.longitude`/`.latitude`), which use a plain `CheckConstraint` in `__table_args__` instead. See `/fhir-db-model`'s "Conditionally-required sibling columns" rule.
- **No `UniqueConstraint` on `Identifier.system`/`.value` either — FHIR R4 doesn't require identifier uniqueness at all.** It's a local/profile decision (enforced by a loaded base/country/org profile if a deployment actually wants it), never a hardcoded DB rule. A plain `UniqueConstraint("system", "value", ...)` shipped on 8 resources' identifier child tables (Appointment, AppointmentResponse, Encounter, HealthcareService, Location, PractitionerRole, Schedule, Slot) — not even scoped to `tenant_id` or the owning parent row, so it was a real cross-tenant bug: two unrelated resources in two different orgs could never share the same identifier value under the same system. `OrganizationIdentifier`/`PractitionerIdentifier` already had this right (see their docstrings) — the other 8 are now fixed to match. This generalizes the `CheckConstraint` rule above: no DB-level constraint of any kind unless the base R4 spec text itself requires it on one table/row — a constraint a *profile* might want is the validator's job, never the schema's. The same audit also found a second, related shape: a `UniqueConstraint(<parent>_pk, reference_type, reference_id)` (or `(<parent>_pk, reference_id)` where the table has no `reference_type` column) deduping a 0..* Reference child table against itself, on 43 tables across DiagnosticReport, Observation, MedicationRequest, ServiceRequest, QuestionnaireResponse, Encounter, Appointment, Schedule, PractitionerRole, HealthcareService, and Location. R4 never forbids listing the same reference twice in one of these lists either — `OrganizationEndpoint` already had the right shape (no constraint, see its own docstring) the whole time; the other 43 are now fixed to match (migration `dc04b2b10995`).
- **No comma-separated-Text exception for `0..*` scalar lists — always `ARRAY(...)`.** `daysOfWeek[]` (`LocationHoursOfOperation`/`HealthcareServiceAvailableTime`/`PractitionerRoleAvailableTime.days_of_week`) briefly was a documented comma-Text exception, justified as "never filtered individually, so a child table would add a join for nothing" — that reasoning only argues against a *child table*, not against a plain array column (which isn't a join). Fixed on all three; don't recreate the same conflation for a future field.
- **A `0..*` scalar list that also carries a FHIR `required` binding is `ARRAY(Enum)`, not `ARRAY(String)` — this is the one exception to "DB constraints only when R4 requires them," because here R4 *does* require it.** A `required` binding is a closed code list HL7 defines completely, with no profile able to extend it, so typing the column as a real Postgres enum array mirrors the spec's own enumeration rather than inventing a rule beyond it — the same reasoning this project already applies to every *single*-value code column (`LocationModel.status`/`.mode`, etc.), just extended to the array case. `daysOfWeek[]` was the one array-of-code field in the codebase still using plain `ARRAY(String)` with enforcement left to the Pydantic schema layer alone; fixed on `LocationHoursOfOperation`/`HealthcareServiceAvailableTime`/`PractitionerRoleAvailableTime` (migration `5fcb63494189`) — each gets its own `<resource>_day_of_week` Postgres enum type (not shared across resources, matching this codebase's established "one enum class per resource+field even for identical value sets" convention, see `app/models/appointment_response/enums.py`'s docstring). The mapper reads each array element back through `fhir_enum()`, same as any other enum-typed column. A `0..*` scalar list with **no** binding at all (`Address.line`, `HumanName.given`/`prefix`/`suffix`) stays plain `ARRAY(String)` — this exception is specifically for the required-binding case, not scalar arrays in general.
- **Every resource gets an `extension` JSONB column — it's not resource-specific.** `extension[]` (0..*) is inherited from base `DomainResource`, not a per-resource field, so every resource's main table carries one (`Column(JSONB, nullable=False, server_default=text("'[]'"))`, raw `[{url, valueType, value}, ...]`, validated by the profile pipeline rather than the DB) regardless of whether that resource "needs" it today. Currently on Organization, Location, HealthcareService, Practitioner, PractitionerRole, Schedule, Slot, Appointment, AppointmentResponse, Encounter, Questionnaire, QuestionnaireResponse, ServiceRequest, MedicationRequest, Observation, and DiagnosticReport — Appointment, AppointmentResponse, Encounter, Questionnaire, QuestionnaireResponse, ServiceRequest, MedicationRequest, Observation, and DiagnosticReport were all built with it readable AND writable from the start; the other seven's own extension rollout history (five initially shipped read-only) is covered above. See `/fhir-db-model` Step 4a. `modifierExtension` is the semantically-different sibling field (unsafe to ignore if unrecognized, vs. `extension`'s safe-to-ignore) and is a separate, currently-unimplemented gap — not bundled into this fix.
- **A bulk Core `delete()` of a parent CodeableConcept-list row does not cascade to its grandchild coding rows — delete grandchildren first, or PATCH-replacing a populated list throws a `ForeignKeyViolationError`.** None of this codebase's child/grandchild FK pairs (e.g. `AppointmentResponseParticipantType` → `...TypeCoding`) declare `ondelete="CASCADE"`, at either the model or the migration level — `cascade="all, delete-orphan"` on the SQLAlchemy *relationship* only fires on an ORM-level `session.delete(parent_instance)`, not on a Core-level `delete(ParentTable).where(...)` bulk statement, which is what every resource's `patch_full()` uses to replace a sub-resource list wholesale. Discovered building AppointmentResponse (its own `participant_type` patch-replace hit this immediately in testing) — the same latent gap almost certainly exists in every earlier resource's `patch_full()` for any CC-list field whose child rows can carry grandchild coding rows (Slot/Schedule/Appointment's serviceCategory/serviceType/specialty/reasonCode/identifier.type, etc.), simply because no prior smoke test happened to PATCH-replace a list that already had coding rows attached. Fixed for AppointmentResponse by deleting grandchildren via a `.in_(select(ParentTable.id).where(...))` subquery before deleting the parent rows; apply the same fix to a resource's own list-replace block if it's ever actually hit there too — don't assume `cascade="all, delete-orphan"` alone covers a bulk Core delete.
- **A CodeableConcept-list field living inside a 0..* BackboneElement nests 3 levels deep — eager-load every level, or `DetachedInstanceError` at render time.** `Appointment.participant.type` (0..* CodeableConcept, itself inside `participant`, 0..*) needed `AppointmentParticipant` → `AppointmentParticipantType` → `AppointmentParticipantTypeCoding`, the deepest nesting in this codebase so far. The structure itself is nothing new (same child→grandchild pattern as `Identifier.type.coding[]`), but `_with_relationships()`'s `selectinload()` chain has to walk every level explicitly — `selectinload(Parent.participants).selectinload(Participant.types)` alone eager-loads two levels and silently leaves the third (`.types.codings`) lazy, which then blows up as a `DetachedInstanceError` the moment the mapper reads it outside the session (the session is already closed by then, not just lazy — caught by an actual end-to-end smoke test, not by reading the code). The fix is one more `.selectinload(...)` hop: `selectinload(Parent.participants).selectinload(Participant.types).selectinload(ParticipantType.codings)`. Count the levels in a new BackboneElement-of-BackboneElement-of-CodeableConcept shape and eager-load every one.
- **`Reference(Any)` (a field with no enumerable, finite target-type set) needs a plain `String` reference-type column, not a Postgres `Enum`.** Every other polymorphic Reference field in this codebase (`Schedule.actor`, `Appointment.participant.actor`, `Appointment.reasonReference`/`basedOn`/`slot`) still has a small, real, finite list of allowed target types straight from the spec, so each gets its own `Enum` + `parse_reference(ref, SomeEnum)` — which 422-rejects any type string outside that list. `Appointment.supportingInformation` is `Reference(Any)` — genuinely any resource type, no list to enumerate — so forcing it through an `Enum` would 422 every reference to a type this system doesn't happen to model. Use a plain `reference_type = Column(String, nullable=True)` instead, and a tolerant parser (`app.repository.appointment._shared._parse_any_ref`) that splits `"Type/id"` without validating `Type` against anything and never raises — an unparseable shape (an absolute URL, a non-numeric id) just comes back `(None, None)` and falls back to the raw `reference_reference` string + identifier fallback, same as any other unresolvable reference. Never force a true `Reference(Any)` field through the `Enum`-per-field convention used everywhere else.
- Alembic autogenerate enum values are correct (key = value convention); still replace `sa.Enum` with `postgresql.ENUM` pattern in migrations for proper create/drop handling. **The same shared `postgresql.ENUM(..., create_type=False)` object must be referenced by every `op.create_table()` column using that type** — `create_type=False` on a fresh per-column `sa.Enum(...)` literal is silently ignored by `op.create_table()`, causing a deterministic (not a race) `DuplicateObjectError` the moment a second table uses the same type. See `/fhir-db-model` Step 7 for the full failure signature.
- **A `Fhir*Mixin`'s prefix (e.g. `FhirCodingMixin._coding_prefix`) renames only the underlying DB `Column`'s first positional (column-name) argument — never the Python-level `declared_attr` attribute name, which stays the bare `system`/`version`/`code`/`display`/`user_selected` (or `line`/`city`/... for `FhirAddressMixin`, etc.) no matter how many prefixed groups share a row.** Every ORM constructor kwarg, `getattr`, and mapper read against a prefixed embed must use the bare name — `EncounterModel(class_system=...)` raises `TypeError: 'class_system' is an invalid keyword argument`; the right call is `EncounterModel(system=...)`. Only a function building a *plain-JSON output dict's keys* (not touching the ORM at all) should apply the prefix, and only to that dict's own keys, never to the attribute read. First surfaced on `Encounter.class` (the first top-level, non-list bare-Coding field in this codebase) — every earlier prefixed-Coding use happened to be inside its own one-purpose child table where this never came up. Audit any new prefixed mixin use the same way. **Confirmed to bite twice over on `Questionnaire.item`** — `QuestionnaireItemEnableWhen`/`QuestionnaireItemAnswerOption`/`QuestionnaireItemInitial` each combine a prefixed `FhirCodingMixin` (and, on `Initial`, a prefixed `FhirAttachmentMixin` too) with several *other* plain hand-declared `answer_quantity_*`/`value_reference_*`-style columns on the same row — easy to reflexively pass the Coding/Attachment fields through with the same prefixed name as every sibling column around them, both in the repository's ORM constructor calls (`TypeError: 'answer_coding_system' is an invalid keyword argument`) and in the FHIR/plain mapper's own attribute *reads* (silently wrong output, no exception, since `getattr`/attribute access on a nonexistent prefixed name doesn't raise the same way a constructor kwarg does — caught only by actually exercising a live create+read round trip, not by code review).
- **A recursive BackboneElement (one whose own child list is the *same* BackboneElement type, nested to unbounded depth) does not fit the chain-of-`selectinload()` pattern every other 0..*-inside-0..* shape in this codebase uses** — `Questionnaire.item` (`item.item` nests arbitrarily deep) is the first of these built here. Model it as a single self-referential child table with **two** parent-pointing columns on every row, at every depth: a real self-referential `parent_item_id` FK (nullable, NULL = top-level, no `relationship()` needed for it) for the actual tree edge, AND a denormalized `questionnaire_pk` FK straight back to the root resource row (not just to the immediate parent item). The second column is what makes this tractable — one `selectinload(QuestionnaireModel.items)` eager-loads the *entire* tree (every item at every depth) in one extra query regardless of nesting depth, the mapper reconstructs the nested FHIR `item[]` shape in plain Python by grouping that flat list on `parent_item_id` (`O(n)`, no recursive queries), and `patch_full()`'s whole-tree replace becomes a single `DELETE ... WHERE questionnaire_pk = :id` for the item table itself (plus one more `DELETE ... WHERE item_id IN (SELECT id FROM questionnaire_item WHERE questionnaire_pk = :id)` per *grandchild* table — `item.code`/`.enableWhen`/`.answerOption`/`.initial` — since those still only FK to their one immediate parent item, not to the root) instead of walking the tree level by level. Reach for this shape again for any future recursive structure (e.g. a `QuestionnaireResponse.item` rebuild, `Composition.section`). **⚠️ The no-`relationship()`-for-`parent_item_id` choice has a sharp edge at plain ORM-level delete (`session.delete(parent_instance)`, as opposed to `patch_full()`'s own Core-level bulk deletes above, which are unaffected):** SQLAlchemy's unit-of-work orders a `cascade="all, delete-orphan"` collection's per-row DELETEs using the relationship graph it knows about, and a self-referential edge with no `relationship()` object isn't part of that graph — it deletes every `questionnaire_item` row in whatever order the collection happened to load them, which 500s with `ForeignKeyViolationError: ... is still referenced from table "questionnaire_item"` the moment a parent item is ordered before a child that still points at it (confirmed live on `DELETE /questionnaires/{id}` for any questionnaire with more than one level of nesting). The fix is the same Core-level bulk-delete sequence `patch_full()` already uses for its own list-replace — delete the item subtree (and its own grandchildren) via explicit `DELETE ... WHERE questionnaire_pk = :id`/`WHERE item_id IN (...)` statements *before* `session.delete(q)` ever reaches the ORM cascade, rather than adding the `relationship()` back (which would need `remote_side=[id]` and still wouldn't help patch_full's own bulk-delete code path, which never goes through the ORM cascade at all). See `app/repository/questionnaire/core.py`'s `delete()`.
- **Converting a Pydantic schema enum's `.value` into the model-layer Postgres enum must always go by member *name*, never by value — including for enums whose values aren't readable FHIR codes at all.** The established `_model_status`-style helper (Pydantic member → model member, matched by `.name`) already covers hyphenated codes (`in-progress` → `IN_PROGRESS`); it applies just as much to a field like `Encounter.length.comparator`, whose FHIR values are bare comparison symbols (`<`, `<=`, `>=`, `>`) with no identifier-safe form at all. Passing `.value` straight through where the Postgres enum's labels are `LT`/`LE`/`GE`/`GT` throws `InvalidTextRepresentationError: invalid input value for enum ...: "<"` at write time, in both `create_full`'s constructor call and `patch_full`'s setattr. Write a `_model_<field>(value)` converter for every schema-enum-to-model-enum edge, not just the ones that happen to look like hyphenated codes.

## Common Pitfalls

- **Never `response_model=`** — use inline `responses=` + `inline_schema()`
- **`/me` before `/{id}`** — route order matters
- **`status` param shadowing** — rename to `<res>_status` with `alias="status"`
- **Always eager-load** — `_with_relationships()` on every serialized query
- **Session-per-operation** — never hold a session across multiple repository calls
- **`model_dump(exclude_unset=True)`** in PATCH to only apply provided fields
- **No `user_id` / `org_id` / audit fields in a request example** — the schemas are generated from HL7's definition and none of them is a FHIR element; `user_id` (Patient, Practitioner) is set only by its own `PUT .../user` call (or `?link_me=true`)
- **`inline_schema()` at module level** — not inside route handlers
- **No sub-resource routes** — children are elements of the stored document, read and replaced through the parent
- **Verify `/openapi.json`** after any schema change before marking task done
- **Fixed, but easy to regress: a create route's `format_response(...)` call must pass `status_code=status.HTTP_201_CREATED` explicitly.** `format_response()`/`format_list_response()`/`format_paginated_response()` (`app/core/content_negotiation.py`) default to `status_code=200` and always build a plain `JSONResponse(...)` — FastAPI uses a *returned* `Response` object's own status verbatim and ignores the route decorator's `status_code=` the moment the handler returns a `Response` instance instead of a plain dict, so the decorator's `status_code=201` is cosmetic (OpenAPI docs only) unless the call site also passes it. Every existing create endpoint (Organization, Location, HealthcareService, Practitioner, PractitionerRole, Schedule, Slot, Appointment, AppointmentResponse, Encounter, Questionnaire) now does this — confirmed live, `POST` returns a real `201`. **A new resource's create route must do the same** — `return format_response(fhir, plain, request, status_code=status.HTTP_201_CREATED)` — or it silently reverts to 200 despite a correct-looking `status_code=201` decorator.
