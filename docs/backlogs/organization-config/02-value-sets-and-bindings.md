# 2. Value sets and bindings: which list of codes each field uses, per organization

## Terms

- A **CodeSystem** is a vocabulary (LOINC, SNOMED CT, RxNorm, or an organization's own).
- A **ValueSet** is a chosen subset of codes, by URL ("the clinic's orderable services"). Its `url` is a canonical URL
  (see [01-canonical-urls.md](01-canonical-urls.md)); its `name`/`id` is the readable part of that URL
  (`.../ValueSet/kumaran-medications`).
- A **binding** says "this field of this resource draws its codes from this value set, with this strength"
  (`required`, `extensible`, `preferred`, `example`).

## What exists today

On this server (`app/models/terminology/terminology.py`, `docs/terminology-service/06-validation-and-field-bindings.md`):

- `TerminologyFieldBinding` maps `(resource_type, field_name)` to one value set, with `binding_strength`, `multiple_allowed`,
  `active`. It is **unique on `(resource_type, field_name)` and has no organization**: one binding per field for the whole
  platform. It is written by seed scripts (`app/terminology/seed_field_bindings*.py`), mostly the HL7 R4 bindings.
- Organizations can already add their own **concepts** to a code system (`org_id` on `TerminologyConcept`,
  `docs/terminology-service/07-org-concepts.md`), but not their own bindings, and a per-organization display override was
  built and removed.
- `validate()` reads the binding's own strength, not the value set's, and only in a binary way (strict or not).
- The console asks the server for the list of a field with `FormCode`/`FormConcept`
  (`GET /api/terminology/field`, `terminologyConceptsForField`, by resource + field), so any field that has a binding
  already follows the server's data.

In the console (static, see [06-inventory-of-whats-static-today.md](06-inventory-of-whats-static-today.md)):

- The doctor's pickers for tests, scans and medicines do NOT use the field-binding route. They read a value set by its
  hard-coded canonical URL, kept in `shared/config/orderable-services.json` and `medications.json`
  (`https://hms.drgodly.com/fhir/ValueSet/kumaran-orderable-services`, `...-pathology-tests`, `...-imaging-studies`,
  `...-medications`).
- Which list serves which field is decided in console code: the consultation's test form uses the orderable list, the
  medicine picker uses the medications list, the `ServiceRequest.category` picker uses a 5-concept SNOMED list, the
  document-type picker uses the "Document Type" value set, the vitals choices (oxygen supplementation, capillary refill)
  are fixed arrays in `shared/entities/vitals.ts`, and the lifestyle choices are fixed arrays too.

## The requirement

An organization defines, for **every coded field the platform writes**, which value set it uses. Examples the owner named:

| Resource and field | Today | Should be |
|---|---|---|
| `MedicationRequest.medication[x]` / `Medication.code` | the clinic's medications list, URL in a console JSON | a binding the organization owns, pointing at the organization's medications value set |
| `ServiceRequest.code` | the clinic's orderable list (LOINC), URL in a console JSON | a binding to the organization's orderable value set (and its pathology / imaging sub-lists) |
| `ServiceRequest.category` | 5 SNOMED codes, fixed | a binding to a value set the organization can edit |
| `ChargeItemDefinition.code`, `ChargeItem.code` | LOINC code of the test, or the medicine's coding | a binding to the same lists, so a price can only be made for something orderable |
| `ActivityDefinition.code`, `.kind`, `.topic` | free or fixed | bindings |
| `DocumentReference.type`, `.category` | "Document Type" value set / left off | bindings, with the FHIR server limits flag (`FHIR_SERVER_LIMITS`) driven by the organization's terminology setup |
| `Observation.category`, `.interpretation`, `.valueCodeableConcept` for vitals | fixed codes / text only | bindings |
| `Specimen.type`, `SpecimenDefinition.typeCollected` | a terminology picker | bindings |
| every field where the standard already defines a binding (Patient.gender, ...) | global HL7 bindings | unchanged default, overridable where FHIR allows (`extensible`, `preferred`, `example`) |

### Behaviour

1. **Bindings become organization-scoped with a platform default.** Resolution order for `(resource_type, field_name)`:
   organization binding, else platform binding, else none. The unique key becomes
   `(org_id, resource_type, field_name)`, with `org_id NULL` meaning the platform default.
2. **The binding stores the value set by its canonical URL**, not an internal id only, so a binding survives a reload of the
   terminology and reads well in an export.
3. **Binding strength is honoured** as FHIR defines it, not binary: `required` refuses a code outside the set,
   `extensible` accepts it only with a text explanation or when no code fits, `preferred` and `example` never refuse. (This
   is a separate fix to `validate()`, listed in `docs/terminology-service/06-validation-and-field-bindings.md`; it is a
   prerequisite for "the administrator chooses the strength".)
4. **Refusing codes outside the list.** Today the HMS server only checks a medicine's code system is RxNorm or SNOMED CT and
   takes a test's LOINC code as sent. With a `required` binding the server rejects a code that is not in the organization's
   value set, with an error that names the field and the value set.
5. **Value sets themselves are organization data.** An organization can create a value set (name, URL from the pattern in
   [01](01-canonical-urls.md), purpose, status), add and remove codes from known code systems, and add its own codes to its
   own code system. The `kumaran-*` value sets in `data/Kumaran` are then just the first organization's content, loaded
   through the same API, not special files.
6. **Where a value set is used** is visible on its page: the list of bindings that point at it (resource, field, strength)
   and the records that use its codes (count). Deleting or retiring a value set that a `required` binding uses is refused
   until the binding is changed.
7. **Defaults ship with the platform.** A new organization starts with the standard HL7 bindings and a starter set of
   value sets for the clinical fields above, so nothing breaks before anyone configures anything.

## Console consequences

- `FormCode`/`FormConcept` already resolve a list by `(resource, field)`; every console picker moves onto that route.
  The hard-coded value set URLs and the three config files go away (their decoration part is in
  [04-clinic-lists-and-categorisation.md](04-clinic-lists-and-categorisation.md)).
- A field with no binding falls back to free text (as for `example` bindings), never to an empty broken picker.
- The console never contains a code system URL for a clinical field, except the fixed external ones it must write
  (`http://loinc.org`, `http://snomed.info/sct`, RxNorm) when it builds a Coding from a chosen concept.

## Open questions

- Is the unit of configuration the value set, the binding, or both in one screen? Recommendation: a "Lists" screen
  (value sets, the main object the administrator thinks in) with a "Used by" tab that shows and edits the bindings.
- Versioning of a value set when codes change: immediate for drafts, a new version for `active` ones?
- Multi-language designations (Hindi, Tamil) per code: part of this model or of
  [04](04-clinic-lists-and-categorisation.md)? Recommendation: designations with a language are part of the concept's
  per-list data, see 04.
