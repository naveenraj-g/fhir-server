# Kumaran medicines (the clinic's own stock list)

Source: the clinic's stock list from its current system (EMRD), 28 Dec 2026: a PDF (product number, name, generic name,
batches, stock, cost and selling price) and an Excel sheet (all products, with stock but no prices). Both sit outside this
repository, in `hms/data/kumaran-care-center/medications`. `stock.csv` was made from them once (the PDF's prices, the Excel's
extra products). Names, forms and prices are the clinic's; the classification into medicine or supply is a first guess.

## One file to edit

`stock.csv` (one row per product; the columns are listed at the top of `scripts/kumaran_client_medications/build.py`).
- `kind`: `medicine` or `supply`. Gloves, stents, syringes, drip sets and test kits are supplies; only medicines are written.
- `price_inr`: the selling price (MRP) of ONE unit (`unit`: tablet, capsule, injection, bottle ...). A medicine with no price
  is left out (the build lists them): 62 of the 209 medicines have none yet (they had no stock, so the PDF has no price).
- `composition`: the generic name from the stock list. It is searchable, but the clinic typed it by hand and some are wrong
  (for example NEUROBION FORTE shows "propranol"): check it, fix or clear it in the sheet.
- The codes are the clinic's stock numbers in its own code system `kumaran-medicines` (brands have no RxNorm code).

## Build and check

```
just kumaran-medicine-stock-build                                            # sheet -> generated/ (deletes and rewrites it)
uv run python scripts/kumaran_definitions/seed.py --dir data/Kumaran/client-data/medications/generated/definitions --dry-run
```

`generated/` is made by the script: do not edit it by hand.

```
generated/
  terminology/     CodeSystem-kumaran-medicines, ValueSet-kumaran-medicines (all) and one value set per form
                   (tablets, capsules, injections, liquids, iv-fluids, others)
  definitions/     medications/rx-<code>          one Medication per priced medicine
                   charge-item-definitions/charge-rx-<code>   its price (FHIR R5); also carries "<code system>|<code>" as an identifier
```

## Loading

`seed-kumaran-client-data.sh` (with the laboratory): code system and value sets first, then the Medications and prices.
The old medicines (`data/Kumaran/definitions/medications`) are removed by `scripts/kumaran_definitions/remove_old_medications.py`.

## Not decided yet

- The console still reads the OLD medicine value set (`kumaran-medications`, RxNorm codes, config `medications.json`).
  Switch it to `kumaran-medicines` before the old medicines and their prices are removed, or billing finds no price.
- Supplies (106) are kept in the sheet only; nothing uses them yet.
