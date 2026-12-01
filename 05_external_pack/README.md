# External QC pack: Kestrel Foods (20 invalid invoices)

A third-party test pack with its own buyer (Kestrel Foods Pvt Ltd, GSTIN 29AAKCK4821M1Z0), vendor master,
POs, invoice history and answer key. It shows the engine is not tuned to our own test files: only the
data and the policy file change, never the code.

| Path | What it is |
|---|---|
| `invoices/` | the 20 invoice PDFs (2 scanned) |
| `source/` | the pack as received: `PO_Master_Data.xlsx`, `Test_Answer_Key.xlsx` |
| `data/` | the workbook converted by `04_scripts/import_master_xlsx.py` |
| `rules.yaml` | Kestrel's policy (from the workbook's Matching_Rules sheet) |
| `expected_outcomes.csv` | the answer key, mapped to our statuses (HOLD = NEEDS_REVIEW, REJECT = REJECTED) |
| `extractions.json` | the fields of each invoice, transcribed from the text layer (scans: from the page image). Used by the offline test; it is **not** model output |

## Run it in the app (real extraction with Claude)

Kestrel is the app's only buyer: `04_scripts/seed_data.py` merges this pack's `data/` into the app's vendor
master (`02_test_data/`), and `backend/rules.yaml` is this policy. So the normal server runs these invoices
and the test invoices in `03_test_invoices/` side by side:

```bash
PROCESSING_DATE=2026-11-30 python -m uvicorn app.api:app --app-dir backend --port 8000
```

Then upload the PDFs from `invoices/` in order (INV_01 to INV_20). `PROCESSING_DATE` matches the pack's
processing date, so the date checks give the answer key's results. This folder itself is kept exactly as
received, so the offline test below still runs on the pack's own data and policy only.

## Offline test

`python -m pytest backend/tests/test_external_pack.py -q` runs all 20 through the pipeline and compares
each decision with the answer key.

## Result: 19 of 20

| # | Case | Caught by |
|---|---|---|
| 1 | No grand total | MISSING_FIELD |
| 2 | Vendor GSTIN differs from master | VENDOR_GSTIN_MISMATCH |
| 3 | Extra line not on PO | UNPLANNED_LINE, PO_BALANCE_EXCEEDED |
| 4 | Price 8.1% over PO | PRICE_VARIANCE |
| 5 | Exact duplicate of a paid invoice | DUPLICATE_EXACT |
| 6 | Re-issue `PFMS/1182/R` of paid `PFMS-1182` | DUPLICATE_SUSPECTED (re-issue suffix) |
| 7 | Future-dated | DATE_IN_FUTURE |
| 8 | Cumulative billing over the PO | PO_BALANCE_EXCEEDED |
| 9 | Vendor not in master | VENDOR_UNKNOWN |
| 10, 11 | No invoice number / no date | MISSING_FIELD |
| 12 | PO belongs to another vendor | PO_VENDOR_MISMATCH |
| 13 | No PO, two identical candidates | PO_AMBIGUOUS |
| 14 | 12% GST on an 18% PO | TAX_RATE_MISMATCH |
| 15 | Billed to a different entity | WRONG_BUYER |
| 16 | Lines don't add up to the subtotal | VENDOR_MATH_ERROR |
| 17 | Bank account changed | BANK_MISMATCH |
| 18 | Scan, dated 6 months before its PO | DATE_TOO_OLD, DATE_BEFORE_PO |
| 19 | Scan, CGST+SGST on an inter-state supply | WRONG_TAX_TYPE |
| 20 | Billed 5,000 cartons, 4,200 received | **Not caught: no goods-receipt (GRN) data, so no 3-way match yet** |
