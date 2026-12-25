# Kumaran Gastro and Liver Care Center: orderable services (value sets)

Three FHIR `ValueSet` files for `ServiceRequest.code`, all LOINC (`http://loinc.org`). No code system of our own.

| File | Contents |
|---|---|
| `ValueSet-kumaran-pathology-tests.json` | 40 laboratory tests and panels |
| `ValueSet-kumaran-imaging-studies.json` | 10 imaging studies |
| `ValueSet-kumaran-orderable-services.json` | the two above together (50): bind `ServiceRequest.code` to this one |

**Status: draft.** The list comes from the clinic's public profiles plus tests typical for a gastro and liver clinic. The clinic has not confirmed it. When it does, edit the two small files and regenerate or edit the combined file the same way.

## Medicines

The medicine list (`ValueSet-kumaran-medications.json`) and the `Medication` resources are made from a sheet by a script; see `medications/README.md`.

## Codes are checked

Every code and name was read from `terminology_data/LoincTableCore.csv` (the same file `just terminology-loinc` loads): each code exists, is ACTIVE or TRIAL, and appears once. Names are LOINC's `LONG_COMMON_NAME`, not typed by hand.

## The combined set repeats the codes

The loader (`app/terminology/import_/loaders/fhir_r4.py`) reads only `include` entries with `system` and `concept`, and skips `include.valueSet`. So the combined set lists the codes itself and cannot just point at the other two. Keep the three files in step.

## Loading

Not loaded yet. The loader accepts a folder of `ValueSet-*.json` files, and LOINC must be loaded first (it is):

```
uv run python -m app.terminology.import_.cli --source fhir-r4 --file data/Kumaran
```

Then bind the field (a row in `TerminologyFieldBinding`, for example through `app/terminology/seed_field_bindings.py`): `ServiceRequest` / `code` -> `https://hms.drgodly.com/fhir/ValueSet/kumaran-orderable-services`. Until then the field stays bound to HL7's SNOMED procedure set, which is empty on this server. The canonical address uses `hms.drgodly.com` as a base; change `BASE` if the clinic should use another.

## Notes on specific codes

- Panels (liver, kidney, lipid, CBC, bilirubin, urinalysis, occult blood) are ordered as ONE test and give several results.
- The histopathology codes are LOINC *report* codes (`PATH` class), used here as the thing to order. LOINC has no separate order code for a biopsy.
- FibroScan has two LOINC codes: liver stiffness (kPa) and ultrasound attenuation (CAP, fat score). The clinic may want only one.
- Glucose: fasting, 2 hours after a meal and random are separate codes, because LOINC makes them separate tests.
- Not included: procedures (endoscopy, ERCP, banding, PEG), which are not lab or radiology.


## What is in each set

## Pathology

| Group | LOINC | Name |
|---|---|---|
| Biochemistry: liver | 24325-3 | Hepatic function 2000 panel - Serum or Plasma |
| Biochemistry: liver | 34543-9 | Bilirubin direct and total panel [Mass/volume] - Serum or Plasma |
| Biochemistry: liver | 1975-2 | Bilirubin.total [Mass/volume] in Serum or Plasma |
| Biochemistry: liver | 1968-7 | Bilirubin.direct [Mass/volume] in Serum or Plasma |
| Biochemistry: liver | 6768-6 | Alkaline phosphatase [Enzymatic activity/volume] in Serum or Plasma |
| Biochemistry: liver | 1920-8 | Aspartate aminotransferase [Enzymatic activity/volume] in Serum or Plasma |
| Biochemistry: liver | 1742-6 | Alanine aminotransferase [Enzymatic activity/volume] in Serum or Plasma |
| Biochemistry: liver | 2885-2 | Protein [Mass/volume] in Serum or Plasma |
| Biochemistry: liver | 1751-7 | Albumin [Mass/volume] in Serum or Plasma |
| Biochemistry: pancreas | 1798-8 | Amylase [Enzymatic activity/volume] in Serum or Plasma |
| Biochemistry: pancreas | 3040-3 | Lipase [Enzymatic activity/volume] in Serum or Plasma |
| Biochemistry: kidney | 24362-6 | Renal function 2000 panel - Serum or Plasma |
| Biochemistry: kidney | 3094-0 | Urea nitrogen [Mass/volume] in Serum or Plasma |
| Biochemistry: kidney | 2160-0 | Creatinine [Mass/volume] in Serum or Plasma |
| Biochemistry: kidney | 2951-2 | Sodium [Moles/volume] in Serum or Plasma |
| Biochemistry: kidney | 2823-3 | Potassium [Moles/volume] in Serum or Plasma |
| Biochemistry: sugar and lipids | 1558-6 | Fasting glucose [Mass/volume] in Serum or Plasma |
| Biochemistry: sugar and lipids | 1521-4 | Glucose [Mass/volume] in Serum or Plasma --2 hours post meal |
| Biochemistry: sugar and lipids | 2345-7 | Glucose [Mass/volume] in Serum or Plasma |
| Biochemistry: sugar and lipids | 4548-4 | Hemoglobin A1c/Hemoglobin.total in Blood |
| Biochemistry: sugar and lipids | 100898-6 | Lipid panel - Serum or Plasma |
| Haematology | 57021-8 | CBC W Auto Differential panel - Blood |
| Haematology | 4537-7 | Erythrocyte [Sedimentation Rate] in Blood by Westergren method |
| Coagulation | 5902-2 | Prothrombin time (PT) |
| Coagulation | 6301-6 | INR in Platelet poor plasma by Coagulation assay |
| Coagulation | 11067-6 | Bleeding time |
| Serology | 5196-1 | Hepatitis B virus surface Ag [Presence] in Serum or Plasma by Immunoassay |
| Serology | 13955-0 | Hepatitis C virus Ab [Presence] in Serum or Plasma by Immunoassay |
| Serology | 16126-5 | Helicobacter pylori IgG Ab [Presence] in Serum |
| Serology | 17780-8 | Helicobacter pylori Ag [Presence] in Stool by Immunoassay |
| Tumour markers | 1834-1 | Alpha-1-Fetoprotein [Mass/volume] in Serum or Plasma |
| Tumour markers | 24108-3 | Cancer Ag 19-9 [Units/volume] in Serum or Plasma |
| Urine and stool | 24356-8 | Urinalysis complete panel - Urine |
| Urine and stool | 57803-9 | Occult blood panel - Stool by Immunoassay |
| Urine and stool | 10704-5 | Ova and parasites identified in Stool by Light microscopy |
| Histopathology | 11529-5 | Surgical pathology study |
| Histopathology | 65752-8 | Liver Pathology biopsy report |
| Histopathology | 66114-0 | Stomach Pathology biopsy report |
| Histopathology | 65755-1 | Rectum Pathology biopsy report |
| Histopathology | 66121-5 | Tissue Pathology biopsy report |

## Imaging

| Group | LOINC | Name |
|---|---|---|
| Liver elastography | 77615-3 | Liver stiffness by US.transient elastography |
| Liver elastography | 81894-8 | Liver ultrasound attenuation by transient elastography |
| Ultrasound | 24558-9 | US Abdomen |
| Ultrasound | 28614-6 | US Liver |
| Ultrasound | 103901-5 | US Abdomen and Pelvis |
| X-ray | 24648-8 | XR Chest PA upright |
| X-ray | 24647-0 | XR Chest PA and Lateral upright |
| CT | 41806-1 | CT Abdomen |
| CT | 36424-0 | CT Abdomen WO contrast |
| CT | 79103-8 | CT Abdomen W contrast IV |

## Lab definitions

`definitions/` holds the SpecimenDefinition, ObservationDefinition and ActivityDefinition files for these tests, with a
seed script; see `definitions/README.md` (`just kumaran-definitions-seed`).

## Prices: one ChargeItemDefinition per test (`definitions/charge-item-definitions`)

ChargeItemDefinition is the one resource this server serves in **FHIR R5**, because R5 lets `instance` point at an ActivityDefinition (R4 does not). Each of the 50 tests and scans has exactly one:

- `instance`: `ActivityDefinition/<test>` (the seed swaps our name for the server's id, like every other link). A price is found from its test with `GET /charge-item-definitions/?instance=ActivityDefinition/<id>`.
- `code`: the same LOINC coding as the test; identifiers: `.../identifier/charge-definition|charge-<test>` and `http://loinc.org|<code>`.
- Price: `propertyGroup[0].priceComponent[0]`, `type: base`, `amount` in `INR`. Taxes or discounts later become more components in the same group.

**The prices are DRAFT**, typical of private diagnostic centres in India, so the demo shows real-looking numbers. The clinic's own rates replace them: edit `amount.value` in the file and run the seed with `--update`.

The seed (`just kumaran-definitions-seed`) writes the prices after the tests and checks, before touching the database, that every ActivityDefinition has exactly one price and every price points at a test that exists, so the two cannot drift apart. Add a test: add its ActivityDefinition file and its charge file together.

**Medicines have prices the same way.** Each of the 87 coded medicines has exactly one `charge-med-<id>.json` whose `instance` is `Medication/<id>` (found with `GET /charge-item-definitions/?instance=Medication/<id>`). The amount is per ONE unit (tablet, capsule, vial, sachet, bag or bottle; the price line says which: "Price per tablet"). These files are made by `just kumaran-medications-build` from `medications/prices.csv` (draft prices, to be replaced by the clinic's rates), and the seed writes the medicines BEFORE the prices, so the links resolve. The check above covers medicines too: a Medication with no price, or a price with no medicine, stops the seed.

## Names and descriptions of each code (`designation`)

Every concept in the three value sets also carries two `designation` entries (R4 `ValueSet.compose.include.concept.designation`, language `en`):

- **Synonym** (SNOMED designation type `900000000000013009`): the everyday name the clinic uses ("Liver function test"), the same names as the console's `orderable-services.json`.
- **Definition** (`900000000000550004`): a one-sentence plain description of what the test or scan is for.

**The descriptions are ours, not LOINC's.** The LOINC Core table that was loaded (`LoincTableCore.csv`) has only the code, the long and short names, and the component, property, system and method; it has no description or consumer name. They are written for the demo and a doctor of the clinic should review them. A value set concept has no `definition` element of its own in FHIR (that lives on the CodeSystem concept, here LOINC), which is why `designation` is used.

The terminology loader (`app/terminology/import_/loaders/fhir_r4.py`, `_apply_designations`) stores them when `just terminology-kumaran-valuesets` runs: the Definition goes to `terminology_concept.definition`, each Synonym to `terminology_concept_synonym` (added once), and the concept's `search_vector` is rebuilt from display + definition + synonyms, so both are searchable. The concepts are the shared ones (`org_id IS NULL`), so the wording is the same for every organisation. Running it again is safe.

