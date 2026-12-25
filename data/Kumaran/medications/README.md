# Kumaran medicines (draft starting list)

A starting list of medicines for a gastro and liver clinic, so the demo has something to show. **The clinic has not
confirmed it.** A doctor and a pharmacist must correct it; when the clinic sends its real list, replace `formulary.csv`
(same columns) and rebuild. Nothing here is a prescribing guide: the descriptions only say what a medicine is for, and
the Indian brand names are from memory and must be checked against the clinic's stock.

| File | What it is |
|---|---|
| `formulary.csv` | The sheet to edit: one row per medicine. Open it in Excel (UTF-8). |
| `../ValueSet-kumaran-medications.json` | Made from the sheet. The doctor's medicine list: a FHIR ValueSet, with names, brands and a one-line description on each concept. |
| `../definitions/medications/med-<id>.json` | Made from the sheet. One FHIR `Medication` per row (code, form, ingredient and strength). |
| `prices.csv` | The sheet to edit for prices: `id` (same as the formulary) and `price_inr`, in Indian rupees for ONE unit (a tablet, capsule, vial, sachet, bag or bottle; the unit follows from the form). Every price here is a DRAFT guess of a typical Indian pharmacy price: the clinic must replace it with its own rate. |
| `../definitions/charge-item-definitions/charge-med-<id>.json` | Made from `prices.csv` and the sheet. One FHIR `ChargeItemDefinition` per medicine (R5: its `instance` is the `Medication`, found at seed time by the identifier), like the tests' prices, so a pharmacy bill finds a price by `instance=Medication/<id>`. The tests' prices (`charge-<test>.json`) are not touched by the build. |
| `picker.json` | Made from the sheet. What the doctor's picker in hms-console needs per code: the clinic's name, the brands and the group. Copy it to `hms-console/src/modules/shared/config/medications.json` (or build with `--console <that file>`). The names are NOT read from the synonyms: a SNOMED CT concept arrives with SNOMED's own synonyms, stored first, so the clinic's name cannot be told apart there. |

Do not edit the two generated outputs by hand: change the sheet and run the build.

## The sheet

| Column | Meaning |
|---|---|
| `id` | Short unique name, used for the file and as the record's identifier. Never reuse an id for a different medicine. |
| `ingredients` | `name N unit`, several joined with `;` (`pantoprazole 40 mg; domperidone 30 mg`). A liquid is `lactulose 10 g/15 mL`. |
| `form` | `tablet`, `delayed-release tablet`, `capsule`, `delayed-release capsule`, `extended-release capsule`, `oral solution`, `injection`, `powder for oral solution`, `infusion` ... |
| `route` | oral, intravenous, subcutaneous ... |
| `atc` | WHO ATC class code, when there is one for the single medicine (left empty for most combinations). |
| `group` | Where the picker will group it ("Acid and stomach", "Liver and bile" ...). Not stored in FHIR. |
| `class`, `use` | What kind of medicine it is, and what it is for, in plain words. They become the concept's description. |
| `brands` | Indian brand names, `;` between. They become synonyms, so a doctor who types a brand finds the medicine. They are saved as synonyms of the concept in the terminology database (in the order given, after any synonyms the code system already has, so a SNOMED CT concept lists SNOMED's own first). |
| `us_name` | The name RxNorm uses, if it differs (paracetamol is "acetaminophen", ursodeoxycholic acid is "ursodiol"). |
| `code_system`, `code`, `code_display` | Filled in by the build. Change them to correct a wrong match. |

## Codes: found, never typed

The build looks each row up in the terminology database and writes the result into the three code columns:

1. **RxNorm** when it has that exact medicine, strength and form (69 rows), e.g. `314200` "pantoprazole 40 MG Delayed Release Oral Tablet".
2. **SNOMED CT** otherwise (18 rows). When SNOMED has the exact strength and form that is used; otherwise it is the product with
   the same ingredients ("Product containing domperidone and pantoprazole in oral dose form"), and the strength is kept
   by the `Medication` resource and the name.
3. Nothing found: the row is listed by the build and left out of both outputs. At the moment: `esomeprazole-domperidone`,
   `itopride-50-tablet`, `oral-rehydration-salts`, `methylcobalamin-1500-tablet`. A doctor can still type such a medicine as free text.

RxNorm is a US list: it has no Indian brands and not every Indian combination. That is why the brands are synonyms and
why SNOMED CT is the second source. Both must be loaded in the terminology database (they are). A code system of our own
was not made: a made-up code system makes the FHIR server ask an outside terminology service and the save can time out.
(Whether the server's validator on the VPS accepts RxNorm and SNOMED codes on a `MedicationRequest` has not been tried yet.)

## Build

From the `fhir-server` folder (needs the terminology database for rows that have no code yet):

```
just kumaran-medications-build           # build the outputs
just kumaran-medications-build --write-codes   # also write the codes it found into the sheet
just kumaran-medications-build --offline       # only rows that already have a code (no database)
just kumaran-medications-build --offline --console ../hms-console/src/modules/shared/config/medications.json   # also update the console's picker config
```

Commit the sheet and the generated files together. It stops with a message if two rows end up with one code.

## Loading

Nothing new to run beyond the existing Kumaran seed, which now also covers medicines:

- the ValueSet is loaded with the other value sets (`python -m app.terminology.import_.cli --source fhir-r4 --file data/Kumaran`): names, brands and
  descriptions go into the terminology database, so they are searchable;
- the `Medication` resources are written by `scripts/kumaran_definitions/seed.py` (like the tests), found again by their identifier
  (`https://hms.drgodly.com/fhir/identifier/medication-catalogue`), so re-running adds nothing twice.

On the VPS: `just vps-seed-kumaran --dry-run`, then `just vps-seed-kumaran --org <id>`. The IAM roles need `medication` create, read and update
for whoever manages the catalogue.

## Known limit

The clinic's name, brands and group for the picker live in a console config file generated from this sheet, because the terminology database cannot store them per list. The plan to replace that with data in the terminology and an administration screen is in `hms-console/docs/terminology/clinic-lists.md`.
