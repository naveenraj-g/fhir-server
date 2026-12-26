# Organization config — make URLs, value sets, identifiers and terminology configurable per organization

Status: backlog (nothing here is built). Written 2026-12-26 from a discussion with the product owner. This is the
overview and the reading order; the detail is in the numbered files.

## The idea in one paragraph

Today the way a record is *named* (its canonical URL), *identified* (its identifier systems), and *coded* (which value
set a field draws its codes from, how those codes are grouped and categorised) is decided **in code**: constants in the
console, JSON files next to the console, seed scripts in this repository, and one global setting on this server. An
organization (a hospital or clinic that uses the platform) cannot change any of it without a developer and a deploy.
The goal is the opposite: every organization has its own **configuration** held by this core server (in the database,
scoped to the organization like every other record), changed on screens by that organization's administrators, and read
by every client (the console, the HMS server, the AI agents, future apps). Code only supplies **defaults**.

## Why now: three things that already hurt

1. **A plan definition cannot point at a test.** `PlanDefinition.action.definitionCanonical` must be an absolute canonical
   URL, and this server rejects `ActivityDefinition/<id>` ("Canonical URLs must be absolute URLs if they are not fragment
   references"). None of the clinic's seeded ActivityDefinitions carries a `url`, so the console's picker lists nothing.
   Nobody decided what a test's URL should look like, so nobody set one. (See [01-canonical-urls.md](01-canonical-urls.md).)
2. **The value-set URL is hard-coded twice.** `https://hms.drgodly.com/fhir/ValueSet/kumaran-orderable-services` and
   friends are written in the console's `shared/config/*.json` files AND in this repository's
   `data/Kumaran/ValueSet-*.json`. A second clinic would need both edited. (See
   [02-value-sets-and-bindings.md](02-value-sets-and-bindings.md).)
3. **Groups, brands and categories live in console files.** Which group a medicine is shown under, its brand names, a
   test's kind (laboratory or imaging) and its SNOMED category on the order are in `orderable-services.json` and
   `medications.json`, generated or written by hand, deployed separately from the value set they decorate. The terminology
   database cannot hold them per list. (See [04-clinic-lists-and-categorisation.md](04-clinic-lists-and-categorisation.md);
   the console already has a plan for the data part in its `docs/terminology/clinic-lists.md`.)

## What "dynamic" means here

An organization administrator can, without a developer:

- choose the **domain and path pattern** of the canonical URLs of the resources that organization authors, and see the URL
  every new record gets;
- define **which value set** each coded field of each resource uses, with what binding strength, and add their own value
  sets and codes;
- define the **identifier systems** each resource type carries (patient number, lab order number, invoice number, GSTIN,
  PAN...), how a value is generated, and whether it is required and unique;
- control the **groups, display names, brands, kinds and categories** of the lists the doctor picks from;
- see and change all of this on **administration screens**, with permissions and an audit trail.

Separate backlog, not covered here: **StructureDefinitions (organization-level profiles)**. The server's existing
`canonical_base_url` setting exists only for trying profiles out and is ignored by this design.

Not dynamic, on purpose: the FHIR standard's own systems and profiles (`http://hl7.org/fhir/...`,
`http://terminology.hl7.org/...`, LOINC, SNOMED CT, RxNorm). Those are HL7's and the code systems' namespaces and are
never derived from an organization's domain.

## Principles

- **The core server owns the configuration**, not any client. The console reads it (cached) and never stores a copy;
  that is the whole point of removing `shared/config/*.json`.
- **Tenant-scoped like everything else.** The organization comes from the token's `activeOrganizationId`; a client never
  sends it. Defaults at the platform level, overrides per organization (and later per organization unit).
- **Defaults make it work out of the box.** A new organization that configures nothing gets sensible URLs, the standard
  bindings and the standard identifier systems, exactly like today. Configuring is an upgrade, not a prerequisite.
- **A configured value is validated when it is saved and applied when a record is written**, so a record can never be
  created with a URL, identifier system or code the configuration forbids; and a read never fails because a setting is
  missing.
- **Changing configuration never rewrites history silently.** Existing records keep the URL/system they were written
  with; a change affects new records, and an explicit, previewable "re-apply" job handles old ones when the
  administrator asks for it.
- **Health data is sensitive; configuration is not**, but it is still audited (who changed what, when).

## Files

1. [01-canonical-urls.md](01-canonical-urls.md) — the domain prefix and per-resource URL patterns.
2. [02-value-sets-and-bindings.md](02-value-sets-and-bindings.md) — which value set a field uses, and where each is used.
3. [03-identifiers.md](03-identifiers.md) — identifier systems per resource, generated or entered.
4. [04-clinic-lists-and-categorisation.md](04-clinic-lists-and-categorisation.md) — groups, brands, kinds, categories: the
   static JSON that must become data.
5. [05-config-model-api-and-screens.md](05-config-model-api-and-screens.md) — the data model, the API, the screens,
   permissions, rollout order and open questions.
6. [06-inventory-of-whats-static-today.md](06-inventory-of-whats-static-today.md) — every hard-coded URL, system and
   list found in the console and this repository on 2026-12-26: the checklist of what to replace.
