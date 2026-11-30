# Kestrel QC pack: 19/20

Extraction: anthropic. Processing date 2026-11-30. Data and rules: `05_external_pack/`.

| # | Invoice | Scenario | Answer key | Got | Reason codes | Result |
|---|---|---|---|---|---|---|
| 1 | INV_01_Brightline.pdf | No grand total on invoice | HOLD - Request info from vendor | NEEDS_REVIEW | MISSING_FIELD, PARTIAL_INVOICE | PASS |
| 2 | INV_02_Sahyadri.pdf | Vendor GSTIN does not match vendor master | HOLD - GSTIN mismatch | NEEDS_REVIEW | VENDOR_GSTIN_MISMATCH | PASS |
| 3 | INV_03_Coldchain.pdf | Extra line item not on PO | HOLD - Unauthorised line item | NEEDS_REVIEW | UNPLANNED_LINE, PO_BALANCE_EXCEEDED | PASS |
| 4 | INV_04_Tarang.pdf | Price variance above tolerance | HOLD - Manual review | NEEDS_REVIEW | PRICE_VARIANCE | PASS |
| 5 | INV_05_Meridian.pdf | Exact duplicate of a paid invoice | REJECT - Duplicate | REJECTED | DUPLICATE_EXACT, PO_BALANCE_EXCEEDED | PASS |
| 6 | INV_06_Precision.pdf | Near-duplicate (re-issued with altered number) | HOLD - Possible duplicate | NEEDS_REVIEW | DUPLICATE_SUSPECTED, PO_BALANCE_EXCEEDED | PASS |
| 7 | INV_07_Ganga.pdf | Future-dated invoice | HOLD - Invalid date | NEEDS_REVIEW | DATE_IN_FUTURE, PARTIAL_INVOICE | PASS |
| 8 | INV_08_Konkan.pdf | Split PO - cumulative billing exceeds PO | HOLD - Exceeds PO balance | NEEDS_REVIEW | PO_BALANCE_EXCEEDED | PASS |
| 9 | INV_09_QuickServe.pdf | Vendor not in approved vendor master | REJECT - Unapproved vendor | REJECTED | VENDOR_UNKNOWN | PASS |
| 10 | INV_10_Aravalli.pdf | Missing invoice number | HOLD - Request info from vendor | NEEDS_REVIEW | MISSING_FIELD, EXACT_MATCH | PASS |
| 11 | INV_11_Nimbus.pdf | Missing invoice date | HOLD - Request info from vendor | NEEDS_REVIEW | MISSING_FIELD, EXACT_MATCH | PASS |
| 12 | INV_12_Meridian.pdf | PO number belongs to a different vendor | HOLD - PO / vendor mismatch | NEEDS_REVIEW | PO_VENDOR_MISMATCH | PASS |
| 13 | INV_13_Brightline.pdf | No PO number - ambiguous (two candidate POs) | HOLD - Manual review | NEEDS_REVIEW | PO_AMBIGUOUS | PASS |
| 14 | INV_14_Coldchain.pdf | Wrong GST rate (12% instead of 18%) | REJECT - Return to vendor | REJECTED | TAX_RATE_MISMATCH, PARTIAL_INVOICE | PASS |
| 15 | INV_15_Precision.pdf | Billed to a different legal entity | REJECT - Wrong bill-to entity | REJECTED | WRONG_BUYER, EXACT_MATCH | PASS |
| 16 | INV_16_Sahyadri.pdf | Arithmetic error on invoice | REJECT - Return to vendor | REJECTED | VENDOR_MATH_ERROR, PO_BALANCE_EXCEEDED | PASS |
| 17 | INV_17_Aravalli.pdf | Bank account differs from vendor master | HOLD - Bank detail verification | NEEDS_REVIEW | BANK_MISMATCH, EXACT_MATCH | PASS |
| 18 | INV_18_Konkan_scanned.pdf | Scanned + stale invoice dated before the PO | HOLD - Invalid date | NEEDS_REVIEW | DATE_TOO_OLD, DATE_BEFORE_PO, EXACT_MATCH | PASS |
| 19 | INV_19_Tarang_scanned.pdf | Scanned + wrong GST type (CGST/SGST on interstate supply) | REJECT - Return to vendor | REJECTED | WRONG_TAX_TYPE, EXACT_MATCH | PASS |
| 20 | INV_20_Sahyadri.pdf | Billed qty exceeds goods received (3-way match) | HOLD - Qty exceeds GRN | APPROVED | EXACT_MATCH | GAP |
