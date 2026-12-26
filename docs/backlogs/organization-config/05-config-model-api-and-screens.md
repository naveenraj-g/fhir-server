# 5. The configuration model, the API, the screens, and how to roll it out

A proposal to start the design from; every name here can change.

## Data model (this server, PostgreSQL, tenant-scoped like every table)

Common to all: `org_id` (NULL = platform default), `created_at/by`, `updated_at/by`, `version` (for optimistic concurrency).

- `org_config_domain`: one row per organization: `base_url` (absolute https, no trailing slash), `slug` (short code for
  `{org}`), `status`. Drives [01](01-canonical-urls.md).
- `canonical_url_rule`: `(org_id, resource_type)` unique; `pattern`, `mode` (`fill-if-empty` | `never`), `slug_source`
  (`code` | `name` | `id`), `version_policy`.
- `identifier_rule`: `(org_id, resource_type, kind)` unique; `system`, `label`, `generation` (`none|sequence|pattern`),
  `pattern`, `format_regex`, `format_message`, `required`, `unique`, `use`, `type_concept`, `headline` (bool), `aliases`
  (old systems). Drives [03](03-identifiers.md).
- `identifier_sequence`: `(rule_id, scope)` with `next_value`, `reset_policy`; allocated with `SELECT ... FOR UPDATE` or a
  PostgreSQL sequence per rule, never in application memory.
- `terminology_field_binding`: add `org_id`; unique becomes `(org_id, resource_type, field_name)`; keep `value_set_id`, add
  `value_set_url` for export and for a value set loaded later. Drives [02](02-value-sets-and-bindings.md).
- Per-list concept data on `terminology_value_set_concept` (display, sort order, group id, kind, category, unit) plus
  `terminology_designation` (owner = list concept or group, `language`, `use`, `value`) plus `terminology_list_group`
  (`value_set_id`, `key`, `sort`). Drives [04](04-clinic-lists-and-categorisation.md).
- `org_config_audit`: `(org_id, area, key, before, after, by, at)`. Every change writes one row; nothing is edited without it.

Defaults live as platform rows (`org_id` NULL) created by migration and the seed; an organization's rows override them.

## API (this server) and gateway

- `GET /config/summary`: everything the console needs at start in one answer (domain, rules, bindings by field), with an
  `ETag`; clients cache by it. Nothing in it is secret.
- CRUD per area: `/config/domain`, `/config/canonical-url-rules`, `/config/identifier-rules`,
  `/config/field-bindings`, `/config/lists` (value sets with their per-list data), `/config/lists/{id}/concepts`,
  `/config/lists/{id}/groups`, `/config/audit`.
- Dry runs: `POST /config/canonical-url-rules/preview` and `.../backfill`, `POST /config/identifier-rules/{id}/fill-missing`
  return the planned changes first (`?apply=true` to write), so a bad rule is seen before it touches records.
- Permissions: `org_config:read` and `org_config:update` per area (`canonical_url_rule`, `identifier_rule`,
  `field_binding`, `list`), granted to the `administrator` role by the IAM seed; reading the resolved config is allowed
  to every signed-in user (the console needs it). The organization comes from the token, never from the body.
- The fhir-gql gateway exposes the same operations in its uniform generated style, so the console never calls this
  server directly. HMS server and the AI agents read the same endpoints, so no client keeps its own copy.
- Write-time enforcement lives in the repository layer next to the existing reference check
  (`app/repository/_reference_check.py`): one shared step per write that fills `url`, fills and checks identifiers, and
  checks bound codes, for every resource, with no per-resource list to maintain.

## Screens (hms-console, Administration, one group "Configuration")

1. **Domain and URLs:** the domain, the pattern per resource with a live example URL, and the backfill preview.
2. **Lists:** value sets with their codes, groups, names per language, aliases and brands, kind and category; import from
   a spreadsheet; a "Used by" tab listing the bindings and counts.
3. **Field bindings:** a searchable table of resource and field, the list used and the strength, with a reset to the
   default.
4. **Identifiers:** one card per rule, with the generated example ("OP-2026-000123"), the format check, and the sequence
   state.
5. **Audit:** who changed what.

Built as the other Administration resources are (server table, grid view, quick view, tabbed forms, FHIR JSON where it
applies, dependency check on delete), reading and writing only through the gateway.

## Rollout order (each step is useful alone)

1. **Domain and URL rules, with backfill** (smallest, unblocks plan definitions linking tests). Seed the clinic's tests,
   sample types, result fields and prices with URLs.
2. **Organization-scoped field bindings** and the console pickers moved onto `FormCode`/`FormConcept`; real strength
   handling in `validate()`.
3. **Per-list data and designations**; delete `orderable-services.json` and `medications.json`; the administration
   Lists screen.
4. **Identifier rules and sequences**, starting with the patient number and the bill number.
5. **Remaining static lists** (vitals and lifestyle choices, payment methods, categories) as lists.

## Risks

- **Concurrency of sequences** (two receptions registering at once): allocate in the database transaction.
- **A bad pattern** producing duplicate or invalid URLs: previews, uniqueness checks, dry-run backfill.
- **A configuration read on every write** adds latency: cache per organization with `ETag` and invalidate on change.
- **Existing data written with the old static values** (the `urn:hms:*` keys, the `kumaran-*` URLs): leave readable;
  alias lists keep old systems searchable.
- **A required binding rejecting a note the doctor already typed:** the doctor-facing error must name the field and offer the
  list; free text is allowed only where the binding says so.

## Definition of done for the whole feature

No clinical code system URL, value set URL, domain, identifier system or list group is a literal in the console or in
the seeds that a second organization would have to edit; a new organization can be onboarded on the screens alone.

## Out of scope here

Organization-level **StructureDefinitions (profiles)**: a separate backlog; the server's existing `canonical_base_url`
setting is ignored by this design.
