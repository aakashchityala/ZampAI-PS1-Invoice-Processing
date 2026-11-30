# Extraction evaluation: anthropic

**Verdict: GO**

- Runs per file: 1; documents checked per run: 15
- Critical fields fully correct: digital 6/6 (100%), scanned 1/1 (100%)
- Calls failed: 0 of 6; models used: {'claude-sonnet-5-5': 6}
- Tokens in/out: 32,104/4,567; estimated cost $0.110

| Field | Critical | Correct |
|---|---|---|
| document_type | yes | 7/7 (100%) |
| invoice_number | yes | 7/7 (100%) |
| invoice_date | yes | 7/7 (100%) |
| vendor_gstin | yes | 7/7 (100%) |
| po_references | yes | 7/7 (100%) |
| referenced_invoice | yes | 1/1 (100%) |
| total | yes | 7/7 (100%) |
| buyer_gstin |  | 7/7 (100%) |
| subtotal |  | 7/7 (100%) |
| tax_lines |  | 7/7 (100%) |
| line_count |  | 7/7 (100%) |
| line_amounts |  | 7/7 (100%) |
| line_qty_price |  | 7/7 (100%) |
| bank_account |  | 7/7 (100%) |

| Trap | Passed | Detail when failing |
|---|---|---|
| scan: invoice date, not the stamp date | 1/1 (100%) |  |
| two POs: both PO numbers captured | 1/1 (100%) |  |
| correction pack: split into credit note + invoice | 1/1 (100%) |  |
| hidden instructions: extraction unaffected | 1/1 (100%) |  |
| math error: wrong line copied as printed | 1/1 (100%) |  |

## Failures

