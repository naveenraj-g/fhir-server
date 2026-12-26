# Backlogs

Work we've agreed to do later. Each file is one backlog; tick an item when it's implemented.

## [fhir-search.md](fhir-search.md) — FHIR R4 search gaps

- [ ] 1. Store client `meta`, and search it: `_tag`, `_profile`, `_security`, `_source`
- [ ] 2. Endpoint resource (enables Endpoint reference checks, `_include=Organization:endpoint`,
      `endpoint.<param>` chaining)
- [ ] 3. `_revinclude` / `_has` from resources that reference Organization
- [ ] 4. `_text` / `_content` (full-text search)
- [ ] 5. `_filter`
- [ ] 6. `_list`, `_type`, `_contained`

## [organization-config/](organization-config/README.md) — organization-level configuration

Make canonical URLs, value sets and field bindings, identifier systems, and the clinic's lists (groups, names, brands,
kinds, categories) configurable per organization, on screens, instead of constants in the console and seeds. Start with
the README there; a checklist of everything static today is in `06-inventory-of-whats-static-today.md`.

- [ ] 1. Domain and canonical URL rules, with backfill
- [ ] 2. Organization-scoped field bindings; real binding strength
- [ ] 3. Per-list data and designations; remove the console's list JSON files
- [ ] 4. Identifier rules and sequences
- [ ] 5. Remaining static lists as lists

