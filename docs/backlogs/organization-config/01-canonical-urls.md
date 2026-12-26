# 1. Canonical URLs: the organization's domain and the URL pattern of each resource

## What a canonical URL is, and who needs one

A **canonical URL** is the stable, absolute, globally unique address that *names* a definitional resource, independent of
where it is stored. FHIR uses it as the `url` element of the "knowledge" resources, and other resources point at them by
that URL (type `canonical`), optionally with `|version`.

Definitional resources in this platform that carry a `url`: `ValueSet`, `CodeSystem`, `ConceptMap`, `ActivityDefinition` (tests and scans), `PlanDefinition` (care protocols, order sets), `SpecimenDefinition`,
`ObservationDefinition`, `ChargeItemDefinition` (prices; R5 here), `Questionnaire`, `Library`, `Measure`. Things that
POINT at them by canonical: `PlanDefinition.action.definitionCanonical`, `ServiceRequest.instantiatesCanonical`,
`ChargeItem.definitionCanonical`, `ChargeItemDefinition.derivedFromUri`, `ValueSet.compose.include.valueSet` and `ElementDefinition.binding.valueSet`.

Out of scope here: **StructureDefinition (profiles)**. An organization will also define its own profiles, with their own
canonical URLs, but that is a separate backlog (profiling is its own subject). The server's existing
`canonical_base_url` setting was added only to try profiles out; this design does not build on it and replaces it for
everything below.

Rules FHIR (and this server's validator) enforce: a canonical must be an **absolute** URL (or a fragment reference to a
contained resource). A relative `ActivityDefinition/123` is a *reference*, not a canonical, and is refused where a
canonical is required.

## The problem today

- The clinic's value sets carry `https://hms.drgodly.com/fhir/ValueSet/<name>`, typed by hand in
  `data/Kumaran/ValueSet-*.json` and again in the console's config.
- The clinic's ActivityDefinitions, SpecimenDefinitions, ObservationDefinitions and ChargeItemDefinitions have **no `url`**
  (the clinic data files in `data/Kumaran/definitions` are keyed by id and by a LOINC *identifier*), so nothing can point
  at them canonically. Consequence seen on 2026-12-26: a plan definition's action cannot reference a test.

## What an organization must be able to configure

1. **The domain (the "prefix").** One base per organization, for example `https://hms.drgodly.com` or
   `https://kumaran-clinic.in`. The administrator types it; it must be an absolute `https` URL with no trailing slash; it is
   checked once (syntax), and warned about if it changes after records already use it.
2. **A path pattern per resource type**, with defaults, built from placeholders:
   - `{base}` the organization's domain;
   - `{type}` the FHIR resource type (`ActivityDefinition`);
   - `{slug}` a URL-safe name derived from the record (the code or the name), unique within the type;
   - `{code}` the record's primary code when it has one (the LOINC code of a test);
   - `{org}` the organization's short code (when several organizations share one domain);
   - `{id}` the server id (last resort).

   Defaults, chosen so the URL is readable and stable:
   - ValueSet: `{base}/fhir/ValueSet/{slug}` (what exists today)
   - CodeSystem: `{base}/fhir/CodeSystem/{slug}`
   - ActivityDefinition: `{base}/fhir/ActivityDefinition/{slug}`; PlanDefinition, SpecimenDefinition,
     ObservationDefinition, ChargeItemDefinition, Questionnaire, Library likewise;
3. **Who sets the `url`.** Default: the server fills `url` on create when the client sent none, from the pattern; if the client
   sent one it is kept (after the checks below). The administrator may switch an organization to "never fill, I enter
   them" for a resource type.
4. **Versioning.** Whether `version` is filled (`1`, or a date), and whether a change to an `active` definition creates a
   new version or edits in place. Out of scope for the first cut; recorded so the pattern leaves room for `|version`.

## Checks the server must enforce on write

- `url` is absolute, `https`, within the organization's configured domain (an organization cannot mint URLs under another
  organization's domain), and **unique per type and version across the organization** (FHIR requires a canonical to
  identify one resource).
- A `canonical` element that points at a local definition resolves, or is reported (not refused: it may point at a
  definition that arrives later; refuse only on a syntactically bad canonical).
- The external namespaces (`http://hl7.org/...`, `http://terminology.hl7.org/...`, `http://loinc.org`,
  `http://snomed.info/sct`, `http://www.nlm.nih.gov/research/umls/rxnorm`) are never rewritten.

## Backfill

Existing definitional records without a `url` get one by a **preview-then-apply job**: for each type, list the record,
the URL it would get, and any collision; the administrator confirms; the server writes them. The clinic's seeded tests,
sample types, result fields and prices are the first use (and unblocks plan definitions).

## Consumers that change

- **Console:** the plan-definition action picker (`GET /api/administration/activity-definitions/search?as=canonical`)
  stops hiding tests with no URL (every test then has one); no console code builds a URL.
- **Everywhere a client wrote a value-set URL** (see [02](02-value-sets-and-bindings.md) and [06](06-inventory-of-whats-static-today.md)).

## Open questions

- One domain per organization, or per environment (dev, staging, production share data shapes but not URLs)?
- Is `{slug}` the LOINC code for tests (stable, ugly) or the name (readable, changes)? Recommendation: code where one
  exists, otherwise the name, frozen once created.
- Do organization units (a hospital group with several clinics) inherit the parent's domain? Recommendation: yes, with
  per-unit override.
