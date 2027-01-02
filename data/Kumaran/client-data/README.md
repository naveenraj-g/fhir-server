# Client-given data

What the clinic gave us (price lists, test lists, later medicines), kept as the clinic's own sheets and the files built from them.
One folder per subject; each has its own README and one sheet to edit.

- `laboratory/` the lab test price list (`catalogue.psv`); `just kumaran-lab-build` writes `generated/`.
- `medications/` the clinic's stock list (`stock.csv`); `uv run python scripts/kumaran_client_medications/build.py` writes `generated/`.
