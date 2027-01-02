# Kumaran laboratory catalogue (the clinic's own price list)

Source: photos of the clinic's current system (EMRD), Dec 2026. Names and prices are the clinic's.
Everything else (samples, units, adult reference ranges, profile members) is a typical first guess:
the clinic corrects it later, in Administration or in the sheet.

## One file to edit

`catalogue.psv` (separator `|`, one row per test). Columns and their meaning are at the top of
`scripts/kumaran_lab_catalogue/build.py`. Prices of 0 are kept on purpose. The `note` column marks duplicates the
clinic's screen had (same test listed twice, sometimes at two prices); we kept one row per distinct name.

## Build and check

```
just kumaran-lab-build                # sheet -> generated/ (deletes and rewrites generated/)
just kumaran-lab-seed --dry-run       # the existing seeder, pointed at generated/definitions
```

`generated/` is made by the script: do not edit it by hand.

```
generated/
  definitions/                 same layout as data/Kumaran/definitions (the seeder reads it with --dir)
    observation-definitions/   lobs-<slug>   one per result field
    specimen-definitions/      spec-*        the 7 existing kinds (copied) and 8 new
    activity-definitions/      lab-<slug>    one per test or profile
    charge-item-definitions/   charge-lab-<slug>
    valuesets/                   one per section + kumaran-lab-tests (all), LOINC concepts
```

## LOINC

Every test, result field and value set concept uses LOINC (`http://loinc.org`): the code is a column of the sheet, checked
against `terminology_data/LoincTableCore.csv` (must exist and be ACTIVE), and the display is LOINC's own long name. The
clinic's wording is the definition's title, the text of its code and a synonym in the value sets. A row with no LOINC code
(not mappable, or the same test as another row) stays in the sheet but is not written; `just kumaran-lab-build --report` lists
them, the profile members that were dropped, and the codes the older set (`data/Kumaran/definitions`) already uses.

## Not decided yet

- Overlap with `data/Kumaran/definitions` (50 LOINC-coded tests): about 30 tests have the same LOINC code in both sets, so
  seeding both gives two ActivityDefinitions for one identifier. Decide which set stays before loading.
- Value sets are generated but not loaded or bound to a field yet.
- Profile members are guesses; the clinic corrects them.
