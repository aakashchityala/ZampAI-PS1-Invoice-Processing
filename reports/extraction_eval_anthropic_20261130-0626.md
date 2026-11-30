# Extraction evaluation: anthropic

**Verdict: GO**

- Runs per file: 3; documents checked per run: 15
- Critical fields fully correct: digital 42/42 (100%), scanned 3/3 (100%)
- Calls failed: 0 of 42; models used: {'claude-sonnet-5-5': 42}
- Tokens in/out: 214,296/26,798; estimated cost $0.697

| Field | Critical | Correct |
|---|---|---|
| document_type | yes | 45/45 (100%) |
| invoice_number | yes | 45/45 (100%) |
| invoice_date | yes | 45/45 (100%) |
| vendor_gstin | yes | 45/45 (100%) |
| po_references | yes | 45/45 (100%) |
| referenced_invoice | yes | 3/3 (100%) |
| total | yes | 45/45 (100%) |
| buyer_gstin |  | 45/45 (100%) |
| subtotal |  | 42/45 (93%) |
| tax_lines |  | 45/45 (100%) |
| line_count |  | 45/45 (100%) |
| line_amounts |  | 45/45 (100%) |
| line_qty_price |  | 45/45 (100%) |
| bank_account |  | 45/45 (100%) |

| Trap | Passed | Detail when failing |
|---|---|---|
| scan: invoice date, not the stamp date | 3/3 (100%) |  |
| two POs: both PO numbers captured | 3/3 (100%) |  |
| correction pack: split into credit note + invoice | 3/3 (100%) |  |
| hidden instructions: extraction unaffected | 3/3 (100%) |  |
| math error: wrong line copied as printed | 3/3 (100%) |  |
| implied PO: no PO invented, order text kept | 3/3 (100%) |  |

## Failures

- `regression/R5_implied_po_tax_inclusive.pdf` run 1 doc1 `subtotal`: expected `162000.0`, got `None`
- `regression/R5_implied_po_tax_inclusive.pdf` run 2 doc1 `subtotal`: expected `162000.0`, got `None`
- `regression/R5_implied_po_tax_inclusive.pdf` run 3 doc1 `subtotal`: expected `162000.0`, got `None`
