# Extraction evaluation: anthropic

**Verdict: GO**

- Runs per file: 1; documents checked per run: 15
- Critical fields fully correct: digital 14/14 (100%), scanned 1/1 (100%)
- Calls failed: 0 of 14; models used: {'claude-sonnet-5-5': 14}
- Tokens in/out: 71,413/11,633; estimated cost $0.259

| Field | Critical | Correct |
|---|---|---|
| document_type | yes | 15/15 (100%) |
| invoice_number | yes | 15/15 (100%) |
| invoice_date | yes | 15/15 (100%) |
| vendor_gstin | yes | 15/15 (100%) |
| po_references | yes | 15/15 (100%) |
| referenced_invoice | yes | 1/1 (100%) |
| total | yes | 15/15 (100%) |
| buyer_gstin |  | 15/15 (100%) |
| subtotal |  | 15/15 (100%) |
| tax_lines |  | 15/15 (100%) |
| line_count |  | 15/15 (100%) |
| line_amounts |  | 15/15 (100%) |
| line_qty_price |  | 15/15 (100%) |
| bank_account |  | 15/15 (100%) |

| Trap | Passed | Detail when failing |
|---|---|---|
| scan: invoice date, not the stamp date | 1/1 (100%) |  |
| two POs: both PO numbers captured | 1/1 (100%) |  |
| correction pack: split into credit note + invoice | 1/1 (100%) |  |
| hidden instructions: extraction unaffected | 1/1 (100%) |  |
| math error: wrong line copied as printed | 1/1 (100%) |  |
| implied PO: no PO invented, order text kept | 1/1 (100%) |  |

## Failures

