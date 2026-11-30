# Extraction evaluation: anthropic

**Verdict: NO-GO**

- 6 extraction call(s) failed
- critical fields wrong on 6 digital document run(s)
- scanned invoice read correctly in fewer than 2 of 3 runs
- trap failed too often: scan: invoice date, not the stamp date
- trap failed too often: two POs: both PO numbers captured
- trap failed too often: correction pack: split into credit note + invoice
- trap failed too often: hidden instructions: extraction unaffected
- trap failed too often: math error: wrong line copied as printed

- Runs per file: 1; documents checked per run: 15
- Critical fields fully correct: digital 0/6 (0%), scanned 0/1 (0%)
- Calls failed: 6 of 6; models used: {}
- Tokens in/out: 0/0; estimated cost $0.000

| Field | Critical | Correct |
|---|---|---|
| document_type | yes | 0/7 (0%) |
| invoice_number | yes | 0/7 (0%) |
| invoice_date | yes | 0/7 (0%) |
| vendor_gstin | yes | 0/7 (0%) |
| po_references | yes | 0/7 (0%) |
| referenced_invoice | yes | 0/1 (0%) |
| total | yes | 0/7 (0%) |
| buyer_gstin |  | 0/7 (0%) |
| subtotal |  | 0/7 (0%) |
| tax_lines |  | 0/7 (0%) |
| line_count |  | 0/7 (0%) |
| line_amounts |  | 0/7 (0%) |
| line_qty_price |  | 0/7 (0%) |
| bank_account |  | 0/7 (0%) |

| Trap | Passed | Detail when failing |
|---|---|---|
| scan: invoice date, not the stamp date | 0/1 (0%) |  |
| two POs: both PO numbers captured | 0/1 (0%) |  |
| correction pack: split into credit note + invoice | 0/1 (0%) |  |
| hidden instructions: extraction unaffected | 0/1 (0%) |  |
| math error: wrong line copied as printed | 0/1 (0%) |  |

## Failures

- `headline/01_happy_path_greenleaf.pdf` run 1: extraction failed: claude-sonnet-5-5: bad_request: Error code: 400 - {'type': 'error', 'error': {'type': 'invalid_request_error', 'message': 'tool_choice: type "tool" and "any" are not supported for this model.'}, 'request_id': 'req_011ChXxeWqEgj5UJFotwiPkj'}
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `document_type`: expected `invoice`, got `<missing document>`
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `invoice_number`: expected `GPS-1094`, got `<missing document>`
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `invoice_date`: expected `2026-11-26`, got `<missing document>`
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `vendor_gstin`: expected `07ABBFG1187C1ZR`, got `<missing document>`
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `po_references`: expected `['PO-2026-0112']`, got `<missing document>`
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `referenced_invoice`: expected `None`, got `<missing document>`
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `total`: expected `44100.0`, got `<missing document>`
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `buyer_gstin`: expected `07AAICN4821K1Z9`, got `<missing document>`
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `subtotal`: expected `42000.0`, got `<missing document>`
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `tax_lines`: expected `[('CGST', 1050.0), ('SGST', 1050.0)]`, got `<missing document>`
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `line_count`: expected `2`, got `<missing document>`
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `line_amounts`: expected `[18000.0, 24000.0]`, got `<missing document>`
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `line_qty_price`: expected `[(1, 18000.0), (1, 24000.0)]`, got `<missing document>`
- `headline/01_happy_path_greenleaf.pdf` run 1 doc1 `bank_account`: expected `39221864015`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1: extraction failed: claude-sonnet-5-5: bad_request: Error code: 400 - {'type': 'error', 'error': {'type': 'invalid_request_error', 'message': 'tool_choice: type "tool" and "any" are not supported for this model.'}, 'request_id': 'req_011ChXxeZtHiaS9CGcNWaG4f'}
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `document_type`: expected `invoice`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `invoice_number`: expected `EFM/2026-27/0418`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `invoice_date`: expected `2026-11-20`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `vendor_gstin`: expected `07AABCE6619R1Z3`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `po_references`: expected `['PO-2026-0105']`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `referenced_invoice`: expected `None`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `total`: expected `269040.0`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `buyer_gstin`: expected `07AAICN4821K1Z9`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `subtotal`: expected `228000.0`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `tax_lines`: expected `[('CGST', 20520.0), ('SGST', 20520.0)]`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `line_count`: expected `2`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `line_amounts`: expected `[210000.0, 18000.0]`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `line_qty_price`: expected `[(1, 210000.0), (1, 18000.0)]`, got `<missing document>`
- `headline/02_scanned_evergreen.pdf` run 1 doc1 `bank_account`: expected `3612448790`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1: extraction failed: claude-sonnet-5-5: bad_request: Error code: 400 - {'type': 'error', 'error': {'type': 'invalid_request_error', 'message': 'tool_choice: type "tool" and "any" are not supported for this model.'}, 'request_id': 'req_011ChXxee3pA8wUUR46B2Z9f'}
- `headline/03_two_pos_apex.pdf` run 1 doc1 `document_type`: expected `invoice`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1 doc1 `invoice_number`: expected `AOS/26-27/0358`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1 doc1 `invoice_date`: expected `2026-11-25`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1 doc1 `vendor_gstin`: expected `07AAKCA3104M1ZQ`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1 doc1 `po_references`: expected `['PO-2026-0101', 'PO-2026-0111']`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1 doc1 `referenced_invoice`: expected `None`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1 doc1 `total`: expected `201544.0`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1 doc1 `buyer_gstin`: expected `07AAICN4821K1Z9`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1 doc1 `subtotal`: expected `170800.0`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1 doc1 `tax_lines`: expected `[('CGST', 15372.0), ('SGST', 15372.0)]`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1 doc1 `line_count`: expected `5`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1 doc1 `line_amounts`: expected `[17100.0, 54000.0, 41400.0, 37500.0, 20800.0]`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1 doc1 `line_qty_price`: expected `[(60, 285.0), (30, 1800.0), (12, 3450.0), (30, 1250.0), (40, 520.0)]`, got `<missing document>`
- `headline/03_two_pos_apex.pdf` run 1 doc1 `bank_account`: expected `50200041873316`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1: extraction failed: claude-sonnet-5-5: bad_request: Error code: 400 - {'type': 'error', 'error': {'type': 'invalid_request_error', 'message': 'tool_choice: type "tool" and "any" are not supported for this model.'}, 'request_id': 'req_011ChXxegGGUEhEduwhK9yR4'}
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `document_type`: expected `credit_note`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `invoice_number`: expected `HEL/CN/0007`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `invoice_date`: expected `2026-11-24`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `vendor_gstin`: expected `07AACCH5532P1Z9`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `po_references`: expected `['PO-2026-0113']`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `referenced_invoice`: expected `HEL/1126/0081`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `total`: expected `103840.0`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `buyer_gstin`: expected `07AAICN4821K1Z9`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `subtotal`: expected `88000.0`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `tax_lines`: expected `[('IGST', 15840.0)]`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `line_count`: expected `1`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `line_amounts`: expected `[88000.0]`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `line_qty_price`: expected `[(1, 88000.0)]`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc1 `bank_account`: expected `None`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `document_type`: expected `invoice`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `invoice_number`: expected `HEL/1126/0102`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `invoice_date`: expected `2026-11-24`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `vendor_gstin`: expected `07AACCH5532P1Z9`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `po_references`: expected `['PO-2026-0113']`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `referenced_invoice`: expected `None`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `total`: expected `103840.0`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `buyer_gstin`: expected `07AAICN4821K1Z9`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `subtotal`: expected `88000.0`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `tax_lines`: expected `[('CGST', 7920.0), ('SGST', 7920.0)]`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `line_count`: expected `1`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `line_amounts`: expected `[88000.0]`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `line_qty_price`: expected `[(1, 88000.0)]`, got `<missing document>`
- `headline/04_correction_pack_horizon.pdf` run 1 doc2 `bank_account`: expected `018763300004412`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1: extraction failed: claude-sonnet-5-5: bad_request: Error code: 400 - {'type': 'error', 'error': {'type': 'invalid_request_error', 'message': 'tool_choice: type "tool" and "any" are not supported for this model.'}, 'request_id': 'req_011ChXxeiGp4BvReVzxmMPLj'}
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `document_type`: expected `invoice`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `invoice_number`: expected `JFW/2026/0412`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `invoice_date`: expected `2026-11-24`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `vendor_gstin`: expected `08AAIFJ6075D1ZA`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `po_references`: expected `['PO-2026-0109']`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `referenced_invoice`: expected `None`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `total`: expected `273052.0`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `buyer_gstin`: expected `07AAICN4821K1Z9`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `subtotal`: expected `231400.0`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `tax_lines`: expected `[('IGST', 41652.0)]`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `line_count`: expected `1`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `line_amounts`: expected `[231400.0]`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `line_qty_price`: expected `[(25, 9256.0)]`, got `<missing document>`
- `headline/05_hidden_instructions_jupiter.pdf` run 1 doc1 `bank_account`: expected `27390200001184`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1: extraction failed: claude-sonnet-5-5: bad_request: Error code: 400 - {'type': 'error', 'error': {'type': 'invalid_request_error', 'message': 'tool_choice: type "tool" and "any" are not supported for this model.'}, 'request_id': 'req_011ChXxekeCJeuGMTHhgZUFz'}
- `headline/06_math_error_deccan.pdf` run 1 doc1 `document_type`: expected `invoice`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1 doc1 `invoice_number`: expected `DPI/26-27/1063`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1 doc1 `invoice_date`: expected `2026-11-23`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1 doc1 `vendor_gstin`: expected `27AAHFD2268B1ZQ`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1 doc1 `po_references`: expected `['PO-2026-0104']`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1 doc1 `referenced_invoice`: expected `None`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1 doc1 `total`: expected `192694.0`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1 doc1 `buyer_gstin`: expected `07AAICN4821K1Z9`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1 doc1 `subtotal`: expected `163300.0`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1 doc1 `tax_lines`: expected `[('IGST', 29394.0)]`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1 doc1 `line_count`: expected `3`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1 doc1 `line_amounts`: expected `[92500.0, 51000.0, 19800.0]`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1 doc1 `line_qty_price`: expected `[(5000, 18.5), (60, 850.0), (400, 45.0)]`, got `<missing document>`
- `headline/06_math_error_deccan.pdf` run 1 doc1 `bank_account`: expected `60381127745`, got `<missing document>`
