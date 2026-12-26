# 6. Inventory: what is static today (checklist of what to replace)

Found by searching the console (`hms-console/src`) and this repository on 2026-12-26. It is a starting checklist, not a
proof of completeness: run the same searches (`urn:hms:`, `terminology.hl7.org`, `loinc.org`, `snomed.info`, `rxnorm`,
`ValueSet/`) before closing the feature. Paths are relative to the repository named.

## A. Domains and canonical URLs

- Value set URLs typed in the console: `https://hms.drgodly.com/fhir/ValueSet/kumaran-orderable-services`,
  `...kumaran-pathology-tests`, `...kumaran-imaging-studies` (`hms-console/src/modules/shared/config/orderable-services.json`),
  `...kumaran-medications` (`.../config/medications.json`). The same URLs are in `fhir-server/data/Kumaran/ValueSet-*.json`.
- Definitional records with no `url` at all: the clinic's ActivityDefinitions, SpecimenDefinitions, ObservationDefinitions
  and ChargeItemDefinitions (`fhir-server/data/Kumaran/definitions`, found by identifier, not by URL). Effect: a plan
  definition cannot reference a test. The console picker `GET /api/administration/activity-definitions/search?as=canonical`
  lists only records with a URL.
- The generated medicine price files carry `identifier` `<system>|<code>` and no canonical URL.
- Ignored on purpose: the server's `fhir_validation.canonical_base_url` setting (profiles are a separate backlog).

## B. Identifier systems (hms-console)

Application keys, written as literals:

- `urn:hms:charge`: `billing/entities/billing.ts`, repeated in `laboratory/entities/lab-order.ts`
- `urn:hms:charge-medicine`: `billing/entities/billing.ts`, repeated in `pharmacy/entities/pharmacy.ts`
- `urn:hms:dispense`: `pharmacy/entities/pharmacy.ts`
- `urn:hms:lab-order`: `laboratory/server/infrastructure/orders/order.mapper.ts`
- `urn:hms:lab-specimen`, `urn:hms:lab-result`, `urn:hms:lab-report`, `urn:hms:lab-study`:
  `laboratory/server/infrastructure/work/work.mapper.ts`
- `urn:hms:vital-sign`: `shared/server/vitals/vitals.mapping.ts`
- `urn:hms:lifestyle`: `shared/server/lifestyle/lifestyle.mapping.ts`
- `urn:hms:notice`: `shared/server/notices/communication.ts`

Business identifiers the clinic has no rules for (no format, prefix or sequence it controls): the patient number, the bill
and invoice numbers, the lab order and sample numbers, the practitioner and organization registration numbers. The console shows "the first identifier" of a patient.

Search by external identifier: tests `http://loinc.org|<code>` (`billing`, `laboratory` mappers and readers), medicine
prices `<rxnorm|snomed system>|<code>` (`billing/server/infrastructure/billing/billing.mapper.ts`,
`pharmacy/.../prescription.mapper.ts`).

## C. Code systems and codes written by the console

External, fixed on purpose (HL7 and standards bodies' own namespaces; the console may keep writing them, but the VALUE SET
a field uses must be configurable): `http://loinc.org`, `http://snomed.info/sct`, `http://www.nlm.nih.gov/research/umls/rxnorm`.

HL7 code systems chosen in console code (each is a candidate for a binding the organization can see and, where FHIR allows,
change): `observation-category` (laboratory, imaging, vital-signs, social-history: `laboratory/entities/bench.ts`,
`laboratory/.../work.graphql.service.ts`, `shared/server/vitals`, `shared/server/lifestyle`, `practitioner/entities/chart.ts`),
`v2-0074` (diagnostic service section), `v3-ObservationInterpretation` (H/L/A flags), `v2-0487` (specimen type read from
SpecimenDefinition), `v2-0276` (appointment type WALKIN: `scheduling/entities/booking/directory.ts`),
`appointment-cancellation-reason`, `v3-ActCode` (encounter class: `admissions/entities/admission.ts`,
`shared/server/encounters/visit-encounter.ts`), `v3-ActPriority`, `v3-ParticipationType`, `v3-ParticipationMode` (notices),
`admit-source`, `condition-clinical`, `condition-ver-status`, `medicationrequest-category`, `location-physical-type`
(`administration/entities/location.ts`), `plan-definition-type` (`administration/.../plan-definition.mapper.ts`), `v2-0116`
(bed status, demo data).

Fixed code lists in code: PlanDefinition statuses, types, priorities and behaviours (`administration/entities/plan-definition.ts`),
ActivityDefinition kinds, intents and priorities, `ALLOWED_PARENT_PHYSICAL_TYPES` (the location hierarchy policy,
`administration/entities/location.ts`), `PAYMENT_METHODS` = cash, UPI, card and `CURRENCY` = INR
(`billing/entities/billing.ts`), `VITAL_CHOICES` (oxygen supplementation, capillary refill: `shared/entities/vitals.ts`),
`LIFESTYLE_CHOICES` and `LIFESTYLE_NUMBERS` (`shared/entities/lifestyle.ts`), the referral category (SNOMED 3457005,
`scheduling/entities/referral.ts`), the lab/imaging categories (SNOMED 108252007 and 363679005,
`orderable-services.json` and `laboratory/entities/lab-order.ts`).

`urn:ietf:bcp:13` (MIME type) and a LOINC document type are switched off by the flag `FHIR_SERVER_LIMITS`
(`patients/server/application/medical-records/fhir-server-limits.ts`) until the FHIR server's validator can check them.

## D. Lists and their decoration

- `shared/config/orderable-services.json` (by hand): groups, names, aliases, kinds, categories.
- `shared/config/medications.json` (generated by `fhir-server/scripts/kumaran_medications/build.py`): groups, names, brands.
- Group headings in Hindi and Tamil in the console's message files.
- `fhir-server/data/Kumaran/medications/formulary.csv` and `prices.csv` (a draft price list): the sources of the above.

## E. Bindings (fhir-server)

- `terminology_field_binding` is unique on `(resource_type, field_name)`, platform-wide, no organization.
- Seed scripts `app/terminology/seed_field_bindings.py` and `seed_field_bindings_r4.py` write the HL7 bindings.
- The console's coded fields that do NOT go through a binding (they use a hard-coded value set or a fixed array): the
  doctor's test, scan and medicine pickers, the order category, the vitals and lifestyle choices.

## F. Where the clinic's name is baked in

`kumaran-` as the prefix of every value set id and of the seeded organization data (`fhir-server/data/Kumaran`). A second
organization needs these generated from its own slug, not copied and edited.
