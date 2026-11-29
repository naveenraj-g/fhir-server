# Add a New FHIR Resource

Complete checklist for adding a FHIR R4 resource to this server, **Medplum-style**: the whole resource is stored as one JSON document, and *only the elements a FHIR search parameter filters on* are normalized into columns/tables (the "search index"). Every rebuilt resource is built this way. **Copy the closest one, newest first**: Encounter (most feature-complete: multi-target references, a bare Coding, Period and quantity searches, a participant child table, cross-resource includes), Appointment / AppointmentResponse (multi-target actors, reference tables), Patient (end-user link, partial-date ranges), RelatedPerson (the smallest recent one, a good template for a plain resource), Organization / Location (simplest, plus `near` / hierarchy). All 52 resources that used the old fully-normalized model (one column/table per element, `payload.py`, `plain.py`, flattened References) are rebuilt, so every resource in the repo follows this approach and none of the old one remains. Its old skills are preserved in `docs/legacy/`.

**Always work from the HL7 R4 documentation. Never from memory, never R5.**

| What | URL |
|---|---|
| The resource page (element table + **Search Parameters** table) | `https://www.hl7.org/fhir/R4/<resource>.html` (`#search` for the parameter table) |
| How search works (types, modifiers, prefixes, `_include`, chaining, `_sort`) | `https://www.hl7.org/fhir/R4/search.html` |
| Common params on every resource (`_id`, `_lastUpdated`, `_tag`, ...) | `https://www.hl7.org/fhir/R4/resource.html#search` |
| Every R4 search parameter, with its expression and target types | `https://www.hl7.org/fhir/R4/searchparameter-registry.html` |
| Datatypes (HumanName, Address, ContactPoint, CodeableConcept, Period, ...) | `https://www.hl7.org/fhir/R4/datatypes.html` |
| Validation schema the native validator uses | `fhir.schema.json` (HL7 R4 download) |

Never `https://www.hl7.org/fhir/<resource>.html` (that is R5). `CodeableReference` does not exist in R4.

**This skill covers the fhir-server half.** A resource is only end-to-end when the fhir-gql gateway serves it too (Phase G at the bottom) — we do that after the fhir-server resources are done, when asked.

## ARGUMENTS: $RESOURCE

`$RESOURCE` = the resource name (e.g. `Patient`); `<resource>` = its snake_case form. Paths below use it.

---

## The idea in one minute

- **Write:** the request body *is* a FHIR R4 resource. Validate it as sent (base R4 validation), store it verbatim in `content` (JSONB, minus `resourceType`/`id`/`meta`). Any valid R4 element is kept, even ones nothing searches on. A key that isn't FHIR is a 422.
- **Read:** serve `content` as-is, stamping `id` (public sequence id) and `meta` (from the audit columns). Reads never touch the index tables. Always FHIR R4 JSON — no plain/snake_case form.
- **Search:** one `SearchRegistry` per resource declares every R4 search parameter once. That single declaration drives parsing/validation, SQL, `_sort`, `_include`, the OpenAPI parameter list and `GET /metadata`.
- **Index:** a derived copy of just the searchable values, rebuilt from `content` on every write by `_indexer.py` (the only write-side mapper). Nothing in the index is ever read to build a response.
- **Adding a field later:** if no search parameter uses it, **nothing to do** — it is already in `content`.

---

## Phase 1 — Decide what to index (do this before writing code)

1. Open the R4 resource page. Skip the element table (you store all of it as-is). Read the **Search Parameters** table: for each parameter note its **type**, its **expression**, and (for references) its **target types**.
2. Add the common ones every resource gets: `_id`, `_lastUpdated`. (`_tag/_profile/_security/_source/_text/_content/_list/_has/_type/_filter` are not implemented yet — see `docs/search-architecture/pending-search-capabilities.md`.)
3. For each parameter pick its storage with this table. Every searched string is stored **twice**: as written (answers `:exact`) and normalized (`*_norm`: accents stripped, case-folded via `app.fhir.search.normalize`; answers the default starts-with and `:contains`).

| R4 param type / source element | Index storage |
|---|---|
| `_id` | none — it is the public `<resource>_id` column |
| `_lastUpdated` | none — `coalesce(updated_at, created_at)` |
| token on a 0..1 boolean/code (`active`, `gender`, `status`) | one column on the main table. `Enum(...)` if the code has a `required` binding (closed list), else `String`. |
| string on a 0..1 element (`name`) | `x` + `x_norm` columns (+ a `text_pattern_ops` index on `x_norm` if it is a hot prefix search) |
| string on a plain 0..* list (`alias`) | `ARRAY(String)` pair `x` + `x_norm`, NULL (not `[]`) when empty so `:missing` is `IS NULL` |
| string on a structured 0..* (HumanName, Address) | child table, one row per entry, searched parts only, raw + `_norm` each; `line`/`given`/`prefix`/`suffix` stay `ARRAY(String)` so each is matched on its own |
| `phonetic` | a `phonetic` column of space-padded Soundex codes (`app.core.phonetic.phonetic_key`) |
| token on Identifier | child table: one row per `identifier` × `type.coding` (system, value, type_system, type_code, type_text_norm, type_display_norm) — `identifier_rows()` builds it |
| token on CodeableConcept / Coding (0..*) | child table: one row per coding (system, code, display_norm, text_norm) + a code-less row for text-only concepts — `type_rows()` builds it |
| token on ContactPoint (`telecom`, `phone`, `email`) | child table (system, value, use). R4: the code matches `value`, the `system|` part matches `use` |
| reference, 0..1 | columns `{p}_reference` (raw string), `{p}_type`, `{p}_id` (public id, relative refs only; **no FK**), `{p}_identifier_system`/`_value` — `reference_columns()` builds them |
| reference, 0..* | child table with the same columns — `endpoint_row()` is the model |
| reference to **several resource types** (`Schedule.actor`: Patient \| Practitioner \| ... \| Location) | a child table like the 0..* reference above, plus a plain-string `reference_type` holding the type of each relative `Type/<id>` (read it with a regex, not by position). Search needs a type (`actor=Type/id` or `actor:Type=id`; a bare id is ambiguous → 400) and the type is part of the match. Declare `targets=` with every type the spec allows (the constant in the model package), `chain_targets={t: _registry_of(t) for t in targets if t in _MODELED}` (and a chain that filters `reference_type == target`) - `_MODELED` is derived, never listed (see below) - and **one `IncludeTarget` per target type that is in `_MODELED`** so `_include=X:param` brings in all of them. Existence-check only the types registered in `RESOURCE_REGISTRY`; the others are stored as sent. |
| date / dateTime / instant | a timestamp (or date) column; matched with `date_match` |
| Period (e.g. `PractitionerRole.period` -> `date`) | two timestamp columns from `period_bounds(period)` in `app/repository/_content_index.py`: `*_start` = first instant covered, `*_end` = first instant **after** it (half-open, NULL = open); matched with `period_match` in `app/fhir/search/sql.py`, which implements the R4 range table (`eq` = the search range wholly contains the period, `gt/lt/ge/le` = overlap above/below, `sa/eb` = entirely after/before) |
| Quantity (e.g. `Encounter.length`) | columns `*_value` (Numeric), `*_system`, `*_code`, `*_unit` on the main row (or a child row), matched with `quantity_match(value_col, system_col, code_col, unit_col, value)` from `app/fhir/search/quantity.py`. Syntax `[prefix]number[\|system\|code]`; `eq`/`ne` use the precision the number was written at (`5` is [4.5, 5.5)), `gt/lt/ge/le/sa/eb` the exact number, `ap` ±10%; a system pins the code, `\|\|code` also matches the human unit text; units are compared as written (no UCUM conversion) |
| Quantity that can be an **Age or a Range** (`Condition.onset[x]` / `abatement[x]`) | columns `{p}_low`, `{p}_high` (Numeric; an Age is low = high, an open end is NULL) plus one shared `{p}_system`, `{p}_code`, `{p}_unit` (from the low bound, else the high one); matched with `quantity_range_match(low, high, system, code, unit, value)` — R4 range semantics (`eq` = the search range wholly contains the target; `gt/lt/ge/le` = overlap above/below; `sa/eb` = entirely after/before; an open end overlaps everything on its side). The other `onset[x]` choices need their own columns: dateTime / Period as `*_date_start/_end` (`period_bounds`), string as `x` + `x_norm` |
| uri (`Procedure.instantiatesUri`, 0..* uri) | child table with one `uri` column per value (or a column when 0..1); matched with `uri_match(col, value, modifier)` in `app/fhir/search/sql.py` — exact and case-sensitive; `:below` = stored starts with the value, `:above` = stored is a prefix of the value (both as substring comparisons, so they are case-sensitive on SQLite too) |
| canonical URL list (`Procedure.instantiatesCanonical`) | rows in the shared reference table holding the raw URL (and the parsed `Type/<id>` when it is relative); a custom match that also lets an unversioned URL find stored `url|version` values |
| a bare `Coding` (0..1, not a CodeableConcept — Encounter `class`) | three columns `{p}_system`, `{p}_code`, `{p}_display_norm` on the main row, matched with `token_match` / `coded_token_match` |
| number (`RiskAssessment.prediction.probability`, a decimal or a Range) | two Numeric columns `{p}_low`, `{p}_high` (a decimal is a point: low = high; an open Range end is NULL) — one row per element in a child table when it repeats; matched with `number_range_match(low, high, value)` from `app/fhir/search/quantity.py`. Syntax `[prefix]number`, R4 range semantics (the same as `quantity_range_match`: `eq` = the search range wholly contains the target, `gt/lt/ge/le` = overlap above/below, `sa/eb` = entirely after/before, `ap` ±10%), matched at the precision the number was written at; a number takes no unit, so a `\|` is a 400. Register the parameter with `"number"` as its type and `frozenset({"missing"})` as its modifiers |
| composite (`Observation.code-value-quantity`, ...) | no storage of its own: the values it pairs live in child rows that carry a `slot` (which element of the resource — the resource itself = 0, its n-th repeating element = n — a row came from), e.g. `observation_token` + `observation_value`. Declare the `SearchParam` with `type="composite"`, no modifiers, and a `match` builder that splits the value with `split_composite(value, n)` (`app/fhir/search/composite.py`) and requires a row for each part **with the same slot** (an `EXISTS` of the first part's row containing an `EXISTS` of the second's, `.correlate(M, first)`); see `_composite()` in `app/repository/observation/search.py`. A `combo-*` parameter is the same trick on a union (`param IN (...)`) |
| `near`-style special | a custom matcher in the resource's `search.py` (see Location `near`) |

> **Several parameters of the same shape?** Use **one shared table with a `param` column** instead of one table each: HealthcareService keeps its five CodeableConcept token parameters in `healthcare_service_token` and its three 0..* reference parameters in `healthcare_service_reference`. Build the rows with `functools.partial(Model, param="...")`.

4. **Everything else is not modelled at all.** No columns for non-searched elements, no `extension` column (it lives in `content`), no per-row audit columns on index tables, no DB `CHECK`/`UNIQUE` constraints (R4 rules are the validator's job; identifier uniqueness is a profile decision).
5. Nullability follows real cardinality — never a stricter-than-spec `NOT NULL`. (Index columns are all nullable; only `content` is `NOT NULL`.)
6. State which references the resource holds to other resources, and whether any resource that points *at* this one is already on the engine (that decides `_include` / `_revinclude` targets).

---

## Phase 2 — Files to create or change

Copy Organization (`app/**/organization/**`), the simplest example, or Practitioner (user-scoped + `/me`, names/telecom/communication). Location adds a special param (`near`) and cross-resource includes.

### A. Model — `app/models/<resource>/`
- `core.py` — `<Resource>Model(TenantAuditMixin, Base)`:
  - `id` (BigInteger PK, never exposed) + public `<resource>_id` (BigInteger via `Sequence("<resource>_pub_seq", start=<next free block from CLAUDE.md>, ...)`, `unique`, `index`, `server_default=seq.next_value()`)
  - `content = Column(JSONB, nullable=False)`
  - the 0..1 index columns from Phase 1
  - relationships to each index child table with `cascade="all, delete-orphan"`
  - a docstring with the **search parameter → storage** table (Organization's is the template)
- one file per index child table (`identifier.py`, `name.py`, `telecom.py`, `address.py`, `type.py`, ...) — **no `TenantAuditMixin`**, FK column named `<resource>_pk` (never `<resource>_id`, which is the public id), `back_populates` both ways
- `enums.py` if a column or child table needs a resource-specific enum (shared ones: `app/schemas/enums.py`, `app/models/enums.py`; a shared Postgres type is always `create_type=False`). A reference's `{p}_type` is a plain string, never an enum
- `__init__.py` exporting every class
- `migrations/env.py` — import the new models so autogenerate sees them

### B. Migration — `migrations/versions/<rev>_<resource>_content_jsonb_and_search_index.py`
- **The downgrade is not implemented** (one-way; restore from backup) — true of every rebuilt resource's migration. Say so in the module docstring. `down_revision` is the previous head (`uv run alembic heads`; at the time of writing `f1b4c7d0e529`, MeasureReport).
- **New resource:** create `<resource>` (with `content`) + index tables + the `<resource>_pub_seq` sequence (`CREATE SEQUENCE IF NOT EXISTS ... START WITH <N>`; strip autogenerate's false-positive sequence noise). Reuse shared Postgres enums with `postgresql.ENUM(name=..., create_type=False)` — the **same** object in every `op.create_table` that uses the type.
- **Converting an existing normalized resource** (none are left; this is for reference or for a future old-shape table): copy the newest rebuilt one (`l9c4e1a7b503` RelatedPerson, `k8b3d0f6a492` Encounter) and `a7d3f19c2b64` (Practitioner). Steps: add `content` (nullable) → build it per row with a **frozen** copy of the old mapper (copy the helpers into the migration; **never import `app` code**) → drop the old child tables and any enum type only they used → alter/add the index columns (a plain-string `*_type` replaces a per-field Postgres enum; drop that enum) → create the index tables → rebuild the index from `content` with a frozen indexer → set `content` NOT NULL. Non-FHIR state (`user_id`) stays a column, never in `content`.
- **Sequence default:** if the old model took its public id from a Python-side `Sequence` with no server default, the migration must `ALTER COLUMN <resource>_id SET DEFAULT nextval('<resource>_pub_seq')` — the new model relies on `server_default`.
- **Preserve what was sent:** relative references, absolute URLs and logical (`identifier`) references must all survive into `content` exactly; partial dates (`1990`, `1990-05`) stay partial; the index bounds are derived from them.
- **Verify on a scratch database — never the dev DB, and never print the password from `.env`:** create a scratch DB; `alembic upgrade` to the previous head (one command works: `migrations/env.py` commits after each migration, so a long chain no longer runs out of `max_locks_per_transaction`, and a failed upgrade stops at the last migration that succeeded); insert old-shape rows (supply the public id explicitly when the old schema had no server default; asyncpg needs real `datetime` objects, not strings); upgrade to the new head; inspect `content` against what the old rows meant, and the index rows; run `alembic check` and look only for drift on your tables; **drop the scratch DB**. Commands over ~2 minutes get moved to the background — use `run_in_background`.
- Apply to the dev DB only when asked: `uv run alembic upgrade head`.

### C. Schemas — `app/schemas/<resource>/` (generated, fully typed)
The request and response schemas replicate HL7's R4 definition **exactly**: every element, every nested backbone element, HL7's descriptions, `required` elements, `[x]` choices, and a "Search parameters: ..." hint on each element a `SearchParam` reads. They are **generated**, never hand-written (OpenAPI/MCP callers read them):
1. Create `app/schemas/<resource>/{input,response}/` with the `__init__.py` files re-exporting `<R>CreateSchema`, `<R>PatchSchema`, `FHIR<R>Schema`, `FHIR<R>BundleEntry`, `FHIR<R>Bundle` (copy a rebuilt resource's), plus the package `__init__.py`.
2. Write **temporary stubs** in the two `core.py` files. The generator imports the whole app *before* it writes anything (it reads each resource's current example, router prefix and ID sequence), so these classes must exist and must **not** import `app.schemas.fhir_resources.<resource>`, which does not exist yet. Take the example from exactly these places (the generator reads `model_config`) and keep the constant names:

   ```python
   # input/core.py (temporary)
   from pydantic import BaseModel, ConfigDict

   _CREATE_EXAMPLE = {"resourceType": "<R>", ...}   # a genuine R4 body
   _PATCH_EXAMPLE = {...}                           # a merge patch


   class <R>CreateSchema(BaseModel):
       model_config = ConfigDict(json_schema_extra={"example": _CREATE_EXAMPLE})


   class <R>PatchSchema(BaseModel):
       model_config = ConfigDict(json_schema_extra={"example": _PATCH_EXAMPLE})
   ```

   ```python
   # response/core.py (temporary)
   from pydantic import BaseModel


   class FHIR<R>Schema(BaseModel):
       pass


   class FHIR<R>BundleEntry(BaseModel):
       pass


   class FHIR<R>Bundle(BaseModel):
       pass
   ```

   Everything the app imports for this resource must already exist: the model (with `<resource>_id_seq` in `app/models/<resource>/core.py`), the `SearchRegistry` (`app/repository/<resource>/search.py`, read for the hints), the repository, service, DI and router, and the shared registrations of step I.
3. **Examples must work as they are** (callers send them unchanged): every element R4 requires; no relative `reference` to a record that may not exist (name it by `type` and `display`); no `example.org` URLs (use `https://fhir-server.dev/fhir/...`); nothing the configured country profile refuses; and a patch example that leaves a valid resource (null the other `[x]` choice). Response examples are derived from the create example.
4. Run `uv run python scripts/generate_fhir_datatypes.py` (only if the datatypes changed) then `uv run python scripts/generate_fhir_resources.py`. It writes `app/schemas/fhir_resources/<resource>.py` (the whole resource and `<R>Patch`, the merge-patch variant with top-level elements optional) and replaces the stubs with the thin `input/core.py` / `response/core.py`, keeping the example. It regenerates every resource, so check `git diff` shows only what you expect. To change a model, change the generator and regenerate; hand edits are overwritten.
- Datatypes come from `app/schemas/fhir_datatypes/` (HL7's categories: primitive / general / metadata / special). The search-result wrapper (`FHIRBundle`, searchset entries/links) is `app/schemas/common/`; the served `meta` is `fhir_datatypes.Meta`. There is **no** `Plain*` / `Paginated*` schema.
- `extra="ignore"` - the **raw body**, not the model, is validated by the base R4 validator and stored; Pydantic is the typed contract and an early 422 (R4's required elements, required-binding codes as enums). Tenant/audit fields are never in the body.
- Responses go through `inline_schema()` (`app/core/schema_utils.py`), which publishes definitions once under `components.schemas`; two different Pydantic classes must not share a name.

### D. Mapper — `app/fhir/mappers/<resource>/`
- `fhir.py` — `to_fhir_<resource>(row)` is one line: `content_resource("<Resource>", row.<resource>_id, row)` (`app/fhir/mappers/content.py`)
- `__init__.py` — export it
- **No `plain.py`, no `payload.py`** — the body is already FHIR.

### E. Repository — `app/repository/<resource>/`
- `_indexer.py` — `index_columns(document)`, `index_rows(document)` → `{relationship: [rows]}`, `INDEX_RELATIONSHIPS`, plus reference collectors. Compose the builders in `app/repository/_content_index.py` (`identifier_rows`, `type_rows`, `endpoint_row`, `reference_columns`, `strings`, `norms`, `relative`). This is the only place that knows how a document maps to the index.
- `search.py` — `<resource>_search()` (`@cache`) returning a `SearchRegistry`: one `SearchParam(name, type, description, expression, match, present, modifiers, sort=..., targets/chain/hierarchy for references)` per parameter, plus `summary_elements` (the Σ elements from the R4 page), `includes`/`revincludes` (`IncludeTarget`), `default_sort`, and `_register_kind()` (a `ResourceKind` so the engine can render the resource and build `fullUrl`s). Builders to reuse from `app/fhir/search/sql.py`: `string_match`, `array_string_match`, `token_match`, `token_condition`, `coded_token_match`, `token_text_match`, `date_match`, `reference_match`, `reference_target`, `earliest`, `ArrayAggregate`. Every condition reads **only index columns** and EXISTS-correlates child tables to the main row.
  - **A parameter that is a narrowed view of a multi-target reference** (`patient` = `subject` narrowed to Patient; `practitioner` = `participant` narrowed to Practitioner): its `present()` / `:missing` condition must be `and_(<reference present>, type_col.is_not(None), type_col == narrowed)`. Without `type_col.is_not(None)`, SQL three-valued logic makes `:missing=true` miss a row that holds only a logical identifier (shipped wrong in Encounter and AppointmentResponse once; both have regression tests).
  - **Cross-resource targets are never listed by hand.** `_MODELED = MODELED` (`from app.repository._search_targets import MODELED`) is a lazy mapping `type -> (model module, model class, public id column, search module, factory)` derived from `RESOURCE_REGISTRY` and the naming convention - model `<Type>Model` with `<snake>_id`, registry `app/repository/<snake>/search.py::<snake>_search()` - so a rebuilt resource is followable (chain, `_include`) from every reference that can point at it the moment it is registered. **Keep that naming**, or the type silently drops out (`tests/unit/test_search_targets.py` fails). `_model()` / `_registry_of()` read it lazily with `importlib` so registries never import each other at load. Always filter by the element's own list (`[t for t in targets if t in _MODELED]`); never iterate `_MODELED` bare except for a Reference(Any).
  - **Known reference vs Reference(Any):** a known reference's `targets` is the spec's list (a constant in `app/models/<resource>/`); the parser/matcher reject a type outside it (`parser.py` / `sql.reference_target`: that is the "is this type allowed in this field" check). A **Reference(Any)** element's `targets` is `ANY_RESOURCE_TYPES` (`app/models/shared/resource_types.py`, HL7's 148 types): a plain search accepts any valid R4 type, chaining and `_include` follow every rebuilt type. Never hand-write a list of "realistic" types.
  - **`_revinclude` from a resource that points at many types** lives in a neutral module `app/repository/_<resource>_revinclude.py` (see `_encounter_revinclude.py`, `_appointment_revinclude.py`, `_appointment_response_revinclude.py`); each referenced resource's registry calls its helpers.
- `core.py` — `get_by_<resource>_id`, `get_by_<resource>_id_in_org`, `<resource>_belongs_to_org`, `search(request, ctx, ...)` (calls `execute_search(...)`; `extra_conditions=` ANDs a non-parameter scope such as `/me`'s `user_id`), `delete`.
- `full.py` — `create_full(document, org_id, created_by)` and `patch_full(<resource>_id, document, updated_by)`: call `validate_local_references(session, tenant_id, document)` (app/repository/_reference_check.py: every relative `Type/<id>` to a rebuilt resource must exist in the tenant, 422 if not — there is no per-resource `local_references()` any more), store `content=_storable(document)`, set `**index_columns(...)`, `**index_rows(...)`; patch eager-loads the index relationships (`_with_relationships`) and replaces them all. Set `updated_by` explicitly. Resource-specific business rules live here (Organization's partOf cycle check).
- `_shared.py` — `_with_relationships` (re-export the `_reference_shared` helpers you use) and any hierarchy helper.
- `__init__.py` — `<Resource>Repository(_CoreMixin, _FullMixin, BaseRepository)`.

### F. Service — `app/services/<resource>/`
- `core.py` — `get_<resource>_scoped` (403 org-less, 404 cross-org), `search_<resource>s(query, org_id, strict=, fhir_base=)` (`parse_search(...)` → `SearchContext` → repository), `create_<resource>(payload, org_id, created_by, body=)`, `patch_<resource>(...)`, `delete_<resource>`, `_to_fhir`, `_raw`, `_validate_base_r4`, `_log_org_scope_miss`.
  - create: `document = fhir_create_document(raw_body, "<Resource>")` → `_validate_base_r4` → `repository.create_full`
  - patch: load current row → `fragment, touched = fhir_patch_fragment(raw_body)` → `merged = merge_patch_fragment(to_fhir_<resource>(existing), fragment, touched)` → validate `merged` → `repository.patch_full(id, merged, updated_by)`. Merge-patch on top-level elements; a supplied element replaces wholesale, `null`/`[]` clears.
  - Anything that is not a FHIR element but is part of the record (Practitioner's `user_id`, the IAM user it is linked to) never goes in the body or `content`. It is a column set by its own permission-gated call (`PUT/DELETE /<resources>/{id}/user`, scope `<resource>:link`), exactly like Medplum's ProjectMembership link. See Practitioner (`link_user`/`unlink_user`) for the pattern. A resource a person can create for themselves (Patient) also takes `?link_me=true` on create, which links the new record to the caller's JWT `sub` (self-signup, needs only `<resource>:create`); see Patient's `create_patient(link_user_id=...)`.
- `__init__.py` — `<Resource>Service(_CoreMixin)`.

### G. DI — `app/di/modules/<resource>.py`, `app/di/dependencies/<resource>.py`, wired in `app/di/container.py`
Same three lines as Organization.

### H. Router — `app/routers/<resource>/`
- `_responses.py` — `_CONTENT_NEG`, `_ERR_*`, `_SINGLE_200/201`, `_LIST_200` (FHIR content type only, `inline_schema(...)`)
- `core.py` — `APIRouter(default_response_class=FHIRJSONResponse, dependencies=[Depends(require_fhir_json)], ...)`. Routes: `POST /`, `GET /` (search), `POST /_search`, `GET /{id}`, `PATCH /{id}`, `DELETE /{id}` (and `GET /me` **before** `/{id}` if the resource is end-user scoped). Search routes read the raw query (`get_query`/`post_query`), pass `strict_handling(request)`, and answer with `searchset_response(...)`; the OpenAPI parameters come from `search_parameters(registry, ...)`. Every route: `require_permission("<resource>", "create|read|update|delete")`, `actor.org_id` / `actor.sub`, an explicit `logger.info(... "route.<operation_id>")`, `operation_id`/`summary`/`description`/`responses=`. Create returns `fhir_response(..., status_code=201)`. Never `response_model=`.
- `__init__.py` — `APIRouter(prefix="/<resources>", tags=["<Resources>"])`.
- `app/routers/__init__.py` — `from . import <resource> as <resource>` + `__all__` entry.
- `app/core/openapi_tags.py` — add the tag.

### I. Shared registrations
- `app/core/reference_resolver.py` — add `"<Resource>": (<Resource>Model, "<resource>_id")` to `RESOURCE_REGISTRY`. **This one line is what makes every other resource existence-check references to the new one** (the shared check reads the registry: `checkable_types()` = registered types with a content-based model). Also add a row to `tests/integration/reference_check/cases.py` (route + a minimal valid body): `test_every_checkable_type_has_a_case` fails until you do.
  - **Cross-resource wiring is part of the same change, not a follow-up.** For every already-rebuilt resource that can reference the new one (RelatedPerson touched Patient `link`, Appointment `participant.actor`, AppointmentResponse `actor`, Encounter `participant.individual`; Endpoint touched Organization/Location/HealthcareService): (1) nothing to add for chaining and `_include` of an element whose target list already names the type - `_MODELED` is derived and a Reference(Any) takes every rebuilt type; if the element's spec list or a hand-written actor/performer list in that `search.py` does not name it yet, add it there (the existence check is automatic — see above); (2) replace any "accepted, adds nothing" `IncludeTarget` with a real fetch; (3) add the reverse `_revinclude` on the new resource and, through the shared `_*_revinclude.py` helpers, on the others; (4) fix the "stored as sent" wording in comments and CLAUDE.md; (5) run the suites of every resource that can reference the new type: any test that used a made-up id for it now gets a 422 — create a real row, or seed the literal ids with a `tests/helpers/<type>s.py` seeding helper (`seed_service_requests`, `seed_groups`, ...), and add the new resource's `create`/`read` scopes to their `conftest.py` permission lists. A resource that models neither side (Schedule vs. Patient/RelatedPerson) is left alone — say so in the CLAUDE.md paragraph and list the gap.
- `app/fhir/capability.py` — add one line to `SEARCH_REGISTRIES` so `/metadata` lists it; add it to the `expected` map in `tests/integration/capability/test_metadata.py`.
- `configs/config.yaml` — append the name to `routes.enabled` once it is ready to expose (an unlisted router is not mounted by the running server; tests mount every router themselves, see `tests/conftest.py`).
- **Resource counts in tests:** raise the number in `tests/unit/test_openapi_spec.py::test_every_resource_is_published`.
- `CLAUDE.md` — sequence-allocation table (for a rebuild the block already exists); add the resource to the "Medplum-style storage" heading list and write its paragraph (what is indexed, which elements live only in `content`, multi-target/chaining/includes, what is existence-checked on write vs stored as sent, the minimums only the `java_validator` backend enforces, one-way migration, `user_id` or not); update the conformance paragraph's case count; correct other resources' paragraphs that the wiring above changed.
- `docs/search-architecture/pending-search-capabilities.md` — scope + parameter tables.
- **`docs/resource-status.md` — mandatory, same commit.** Move the resource from "Not yet rebuilt" to the rebuilt table (route, parameter count from the registry, sequence, migration revision, commit hash once known), fill its row in the existence-check table, edit the rows of every resource you wired to it, add any new engine capability to its table, close or add open gaps, and bump "Last updated". The file's last section lists the exact triggers.

### I2. Required-binding codes and HL7 alignment
Run the audit in `/fhir-db-model` Step 7: every token parameter that reads a `code` element with a **required** binding is an enum column (array for 0..*, a column on the child row when nested). Register each in `REQUIRED_CODE_STORAGE` in `tests/unit/test_hl7_alignment.py`; that file also checks the registry serves exactly the parameters (and types) HL7 lists for the resource. Reference `*_type` columns stay plain strings; relative references are existence-checked by the shared check (registry entry + `cases.py` row), no per-resource code.

### J. Tests — `tests/` (see `/add-resource-tests`)
`tests/integration/<resource>/{__init__,conftest,support,test_core,test_search}.py`, `tests/conformance/test_<resource>_fhir.py`. `assert_fhir_<resource>` in `tests/helpers/assertions.py` only if the integration tests call it (newer suites assert directly). Plus `tests/unit/` tests for any new engine matcher (e.g. `test_quantity_match.py`).

---

## Phase 3 — Verify

- `uv run python scripts/audit_hl7_live.py` exits 0 (live hl7.org check), and `uv run pytest tests/unit/test_hl7_alignment.py` passes for the new resource (search parameters equal HL7's list; required-binding codes are enum columns).

```bash
uv run python -c "import app.main"                       # imports + DI wiring
uv run pytest tests/integration/<resource> tests/conformance/test_<resource>_fhir.py tests/integration/capability -q
```
- **Regression — only what the change can affect** (CLAUDE.md, "Which tests to run"): the new resource, every sibling resource directory whose files you edited (its partners), plus `tests/unit tests/conformance tests/integration/capability`; `uv run python scripts/affected_tests.py` lists them from `git diff`. Run everything only if you changed existing shared engine behavior — otherwise the owner runs the full regression once all resources are built. `pytest tests` as a whole fails at collection (pre-existing) — always pass directories. Long runs: use `run_in_background` and wait for the completion notification instead of polling.
- `docs/resource-status.md` is updated and its parameter count matches the registry (command at the bottom of that file).
- `uv run ruff check <your paths>` and `uv run ruff format <your paths>` — only the files you changed, never the whole tree.
- Commit only your own files. Foreign uncommitted edits already in the tree (check `git diff` for files you did not touch) stay unstaged. Follow the user's commit instructions (this repo: no co-author line; push to origin main only when asked).
- Open `/openapi.json`: the search parameters must be listed on `GET /` and `POST /_search`, the create body must show the FHIR shape, and there must be no duplicate-operation-id warnings (`warnings.simplefilter("error")` while calling `app.openapi()` finds them).
- `GET /api/fhir/v1/metadata` lists the resource with every search parameter.
- `configs/config.yaml`'s `fhir_validation.enabled` can be `false` locally, which skips base validation entirely, so never rely on it being on. Tests that assert "non-FHIR key → 422" must switch the native validator on themselves (a `native_validation` monkeypatch fixture, as in `tests/integration/practitioner/test_core.py`).
- Migration: verified on a scratch DB as described in B.

---

## Pitfalls learned on earlier resources (check each before declaring done)

- **A FHIR element that is a Python keyword or builtin** (`class`): the generated Pydantic models name it `class_` with `alias="class"`, and the service `_raw` fallback dumps with `by_alias=True`; the stored `content` and the wire always say `class`.
- **Status-like enums store the true FHIR codes** (`in-progress`, `entered-in-error`, `needs-action`, `busy-unavailable`): use `Enum(..., values_callable=lambda e: [m.value for m in e])`; when rebuilding, recreate the Postgres enum if the old one stored underscore names. An unknown code in a search must match nothing (catch `ValueError`), never raise a 500 from the enum cast.
- **0..1 elements the validator won't police:** the native validator and the conformance oracle do not enforce cardinality minimums, and do not reject a one-element array where R4 says 0..1. Only `java_validator` enforces minimums. Document this in the CLAUDE.md paragraph and don't write tests that assume otherwise (conformance guard cases that the oracle accepts must be dropped and noted in a comment).
- **Request bodies:** the raw JSON is validated and stored; a stale flat field from the old API (e.g. `class_code`) must be a 422 (needs `native_validation` in the test). Test helpers that build bodies must not silently consume the stale key (build with `{**body(), **stale}`).
- **Create returns 201 explicitly:** `fhir_response(..., status_code=status.HTTP_201_CREATED)`; the decorator's `status_code=201` alone is cosmetic.
- **Resource-specific route prefixes** are kebab-case plural (`/related-persons`); renaming an old prefix (it was `/related_persons`) is a breaking change — call it out in the CLAUDE.md paragraph and the commit message.
- **Operation ids** must be unique across the app (`create_related_person`, `search_related_persons`…); check `app.openapi()` with `warnings.simplefilter("error")`.
- **Included resources** need a registered `ResourceKind` (via `_register_kind()`) or `_include` of that type fails at render time.
- **Clearing a package before cloning:** delete only the old modules, then recreate every `__init__.py` — `rm *.py` removes the package `__init__`s too (the schema `input/` and `response/` ones were lost once).
- **Pydantic rejects a body missing an R4-required element** (`status`, `subject`, `code`, ... and nested ones such as `notAvailable.description`) with a 422 before the validator runs, so request examples and test fixtures must be complete R4 bodies.
- **Reference(Any)** (`Condition.evidence.detail`): index any relative `Type/<id>` with a plain-string type and declare `targets=ANY_RESOURCE_TYPES` (alias it in the model package, e.g. `EVIDENCE_DETAIL_TYPES = ANY_RESOURCE_TYPES`; `is_any()` checks identity, so do not copy the tuple); chain and `_include` every type in `_MODELED`, one `IncludeTarget` each. `tests/unit/test_search_targets.py` lists the Reference(Any) elements: **add the new one to its expected set**.
- **Check `RESOURCE_REGISTRY` actually has the type** (`grep -n '"<Resource>"' app/core/reference_resolver.py`): old, not-yet-rebuilt models may be missing from it, and then every existence check against the new resource fails with "does not exist" even for a row that does. Add it, plus the model import, in the same change.
- **Never `inspect.signature()` / `get_type_hints()` on repository classes** (see CLAUDE.md, Logging).

---

## Phase G — fhir-gql half

The gateway has no per-resource code: `app/gql/resource/builder.py` builds the get / search / create / update / delete fields of every resource, and one translator class per connector serves them all. In `D:\code\work\projects\fhir-gql`:
- `uv run python scripts/sync_schemas.py` — copies `app/schemas/fhir_datatypes/` and `fhir_resources/` and regenerates `app/schemas/resource_catalog.py` (permission key, resourceType, route prefix, search parameters, includes) from this repo's routers and search registries. Never edit those by hand.
- Add the resource key to `routes.enabled` in its `configs/config.yaml`.
- Add a valid payload to `PAYLOADS` in `scripts/live_check.py` (listed after anything it references).
- Only if the resource needs something beyond the shared shape: `app/gql/resource/extras.py`.
- Raise the resource count in `tests/test_resources.py` and `tests/test_fhir_types.py` for a new resource.
- `uv run --with pytest python -m pytest tests -q`, then `scripts/live_check.py` against **both** `internal` and `medplum`; an import that compiles is not a working connector.

---

## Files added for one new resource (summary)

```
app/models/<r>/            core.py  <index child>.py ×N  enums.py?  __init__.py
migrations/versions/       <rev>_<r>_content_jsonb_and_search_index.py        (+ migrations/env.py import)
app/schemas/<r>/           __init__.py  input/{core,__init__}.py  response/{core,__init__}.py   (core.py generated)
app/schemas/fhir_resources/<r>.py   (generated by scripts/generate_fhir_resources.py)
app/fhir/mappers/<r>/      __init__.py  fhir.py
app/repository/<r>/        __init__.py  _shared.py  _indexer.py  search.py  core.py  full.py
app/services/<r>/          __init__.py  core.py
app/di/modules/<r>.py      app/di/dependencies/<r>.py            (+ app/di/container.py)
app/routers/<r>/           __init__.py  _responses.py  core.py   (+ app/routers/__init__.py)
tests/integration/<r>/     __init__.py  conftest.py  support.py  test_core.py  test_search.py
tests/conformance/         test_<r>_fhir.py                      (+ tests/helpers/assertions.py)
```
Edited, not created: `app/core/reference_resolver.py`, `app/fhir/capability.py`, `app/core/openapi_tags.py`, `configs/config.yaml`, `tests/integration/capability/test_metadata.py`, `CLAUDE.md`, `docs/search-architecture/pending-search-capabilities.md`. Only if the resource needs a search type the engine lacks: `app/fhir/search/sql.py`, `values.py`, `params.py`.
