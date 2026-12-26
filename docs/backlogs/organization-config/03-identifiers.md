# 3. Identifiers: the systems each resource carries, per organization

## Terms

An **Identifier** is `{ system, value }` (plus `use`, `type`, `period`, `assigner`): a business number that identifies a
record in the real world, such as a patient number, a lab order number, an invoice number or a tax number. The `system` is
a URL or URN that says *whose numbering scheme this is*; the `value` is unique inside that system. Nearly every resource
has `identifier`, and searching by it (`identifier=system|value`) is how other systems find a record.

## What exists today

- **The console invents `urn:hms:*` systems in code** to make its own records findable and idempotent, one per use:
  `urn:hms:vital-sign`, `urn:hms:lifestyle`, `urn:hms:charge` (tests), `urn:hms:charge-medicine`, `urn:hms:lab-order`,
  `urn:hms:lab-specimen`, `urn:hms:lab-result`, `urn:hms:lab-report`, `urn:hms:lab-study`, `urn:hms:dispense`,
  `urn:hms:notice`. They are constants spread over the modules; because modules may not import each other, some are
  repeated (the laboratory and the pharmacy each repeat the billing constant).
- **Clinical definitions are found by an external identifier**: a test is found by `http://loinc.org|<code>` on the
  ActivityDefinition; a medicine's price by `<rxnorm or snomed system>|<code>` on the ChargeItemDefinition. Which
  identifier a definition carries is decided by the seed scripts.
- **The generic forms** (`IdentifierFields`) let a user type any system and value on organizations, locations, healthcare
  services, practitioners, roles and patients. The organization's tax identifiers are checked by the country profile
  (GSTIN and PAN for `IN`).
- **Patient registration** takes whatever the server assigns; there is no organization-defined patient number format, no
  prefix, no sequence the clinic controls, and the `identifier` shown in the console lists is "the first identifier".

## The requirement

An organization decides, per resource type, **what identifiers a record carries and how they are produced**.

Per `(organization, resource type, identifier kind)` a rule has:

1. **A name and purpose** ("Patient number", "OP bill number", "Lab order number", "GSTIN").
2. **The system** (URL or URN), built from the organization's domain by default
   (`{base}/identifier/patient-number`) or typed (for an external system such as a government number).
   The system must be unique per rule inside the organization and never reused for a different meaning.
3. **Generation:** `none` (entered by a person), `sequence` (the server assigns the next value atomically), or
   `pattern` (a template such as `{prefix}-{yyyy}-{seq:6}`). Sequences can reset yearly or never, can be per site, and
   must never go backwards or repeat, even with concurrent writers.
4. **Validation:** required or optional, a format (regular expression with a human message), checksum rules for
   government numbers, unique within the system (default yes).
5. **Use and type:** `identifier.use` (`official`, `usual`, `secondary`) and `identifier.type` (from a bound value set,
   for example the HL7 identifier type "MR", see [02](02-value-sets-and-bindings.md)).
6. **Visibility:** whether the console shows it in lists, which one is the "headline" identifier of a patient, and whether it
   is searchable on the desk (today the desks search by name or FULL identifier only).

### Behaviour

- On create, the server adds the generated identifiers the rules call for, if the client did not supply them, and refuses
  a duplicate or a malformed value with an error on `identifier[n].value`.
- Updates never change an assigned identifier unless the rule allows it.
- Internal "technical" identifiers (the console's `urn:hms:*` idempotency keys) are NOT configuration: they are the
  application's own plumbing. They stay in code, but are named in one shared place per module, and are documented as
  reserved systems an organization cannot reuse for a business identifier. (Open question below.)
- The identifier systems the clinic's own tools (hospital information system, a lab analyser, a payer) need to see are
  configured here, so integrations are mapped by the administrator and not by a code change.

## Backfill and safety

- Adding a rule applies to new records only; a "fill missing" job (preview, confirm) can assign values to existing records.
- Changing a system URL is a migration, not an edit: the old system stays valid for search until the old identifiers are
  re-issued (an alias list on the rule).

## Console consequences

- Lists show the headline identifier the rule names, not "the first one".
- Registration screens ask for the identifiers the rules mark as entered, and show the ones the server will assign.
- Patient and bill number searches use the rule's system, so `identifier=system|value` works without the user typing the
  system.

## Open questions

- Should the `urn:hms:*` application keys also become configurable? Recommendation: no, keep them code-owned and reserved,
  but expose them in the rules screen as read-only "system identifiers" so an administrator can see why they exist.
- Per-site sequences (several clinics in one organization): a site is today not a first-class thing; use the managing
  organization / location as the scope.
- Number formats that legally must be gapless (invoice numbers in India): a gapless sequence needs a different allocation
  strategy from a cache-friendly one; decide per rule type.
