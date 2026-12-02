"""Sample processed invoices, so the dashboard is never empty, even right after Reset demo.

Writes 02_test_data/sample/*.csv. The server loads them on every reset as invoices with source "sample".
They use their own vendors (V201-V204) and POs (PO-2026-02xx), which no test invoice uses, so they cannot
change a demo result: no shared PO balance, and the duplicate check only compares a vendor's own invoices.

Dates are stored as days before the processing date, so "overdue" and "held for N days" look the same
whichever day the demo runs.

    python 04_scripts/sample_data.py
"""
import csv
import os

from seed_data import gstin, gstin_is_valid

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "02_test_data", "sample")

VENDORS = [
    dict(vendor_id="V201", legal_name="Malnad Coffee Roasters Pvt Ltd", pan="AAHCM6612K", state="Karnataka",
         state_code="29", city="Chikkamagaluru", address="Survey No. 88, Kadur Road, Chikkamagaluru, Karnataka 577101",
         payment_terms_days=30, contact_phone="+91-8262-235511", bank_name="Canara Bank",
         account_number="110024418873", ifsc="CNRB0000612", remit_email="accounts@malnadcoffee.example"),
    dict(vendor_id="V202", legal_name="Nilgiri Steel Fabricators", pan="AAFFN2204R", state="Tamil Nadu",
         state_code="33", city="Coimbatore", address="SF No. 214, SIDCO Industrial Estate, Kurichi, Coimbatore 641021",
         payment_terms_days=30, contact_phone="+91-422-2671904", bank_name="Indian Overseas Bank",
         account_number="060902000047731", ifsc="IOBA0000609", remit_email="billing@nilgiristeel.example"),
    dict(vendor_id="V203", legal_name="Kaveri Water Systems LLP", pan="AAKFK7781B", state="Karnataka",
         state_code="29", city="Mysuru", address="No. 17, Hebbal Industrial Area, Mysuru, Karnataka 570016",
         payment_terms_days=45, contact_phone="+91-821-2510376", bank_name="Karnataka Bank",
         account_number="4022500100118801", ifsc="KARB0000402", remit_email="finance@kaveriwater.example"),
    dict(vendor_id="V204", legal_name="Western Ghats Spice Co", pan="AAGFW3390D", state="Kerala",
         state_code="32", city="Kochi", address="XL/1182, Mattancherry Bazaar Road, Kochi, Kerala 682002",
         payment_terms_days=30, contact_phone="+91-484-2224518", bank_name="Federal Bank",
         account_number="14450200009917", ifsc="FDRL0001445", remit_email="accounts@westernghatsspice.example"),
]

# po_number, vendor, days_ago, department, description, tax %, (item, description, hsn, qty, uom, unit price)
POS = [
    ("PO-2026-0201", "V201", 60, "Admin", "Coffee beans for office pantries, Q4", 18,
     ("MC-ARB-1KG", "Arabica roasted beans, 1 kg pack", "0901", 500, "PACK", 500.00)),
    ("PO-2026-0202", "V202", 70, "Facilities", "Steel racking for Bommasandra warehouse", 18,
     ("NS-RACK-HD", "Heavy-duty pallet racking bay", "7308", 40, "BAY", 8500.00)),
    ("PO-2026-0203", "V203", 30, "Facilities", "RO water purifiers and annual service", 18,
     ("KW-RO-500", "Commercial RO purifier, 500 L/h, installed", "8421", 8, "NOS", 20000.00)),
    ("PO-2026-0204", "V204", 40, "Production", "Whole spices for the masala line", 5,
     ("WG-SPICE-MIX", "Whole spice blend, bulk", "0910", 1500, "KG", 80.00)),
]

# Each sample is printed as a real PDF and run through the normal pipeline on every reset (offline: the fields
# come from this table, not an AI call), so it opens like any processed invoice. The pipeline makes the decision;
# "expected" is only what these numbers are built to produce, and a test checks they still do.
# id, vendor, invoice number, PO, invoice days ago, processed days ago, qty, unit price,
# tax charged (blank = correct), bank account on the invoice (blank = the master's), hidden text?, expected,
# PO number printed on the invoice (blank = the PO it is for; S09 has a typo, for the "Link a PO" demo)
INVOICES = [
    ("S01", "V201", "MCR/26-27/0141", "PO-2026-0201", 12, 10, 200, 500.00, "", "", "", "APPROVED"),
    ("S02", "V201", "MCR/26-27/0127", "PO-2026-0201", 41, 38, 126, 510.00, "", "", "", "APPROVED"),       # +2.0%
    ("S03", "V202", "NSF/2026/0388", "PO-2026-0202", 52, 49, 25, 8500.00, "", "", "", "APPROVED"),
    ("S04", "V203", "KWS-2026-0092", "PO-2026-0203", 6, 5, 2, 20000.00, "", "", "", "APPROVED"),
    ("S05", "V202", "NSF/2026/0401", "PO-2026-0202", 3, 1, 17, 8500.00, "", "", "", "NEEDS_REVIEW"),     # over the PO
    ("S06", "V204", "WGS/1126/077", "PO-2026-0204", 8, 6, 700, 80.00, "", "50100388120045", "", "NEEDS_REVIEW"),
    ("S07", "V203", "KWS-2026-0097", "PO-2026-0203", 2, 0, 4, 20000.00, "", "", "yes", "NEEDS_REVIEW"),
    ("S08", "V204", "WGS/1126/071", "PO-2026-0204", 14, 12, 450, 80.00, "2160.00", "", "", "REJECTED"),   # 6%, not 5%
    ("S09", "V201", "MCR/26-27/0152", "PO-2026-0201", 4, 3, 150, 500.00, "", "", "", "NEEDS_REVIEW", "PO-2026-0210"),
]


def write():
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "vendors.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["vendor_id", "legal_name", "gstin", "pan", "state", "state_code", "city", "address", "status",
                    "status_reason", "payment_terms_days", "contact_phone", "bank_name", "account_number", "ifsc",
                    "remit_email"])
        for v in VENDORS:
            g = gstin(v["state_code"], v["pan"])
            assert gstin_is_valid(g)
            w.writerow([v["vendor_id"], v["legal_name"], g, v["pan"], v["state"], v["state_code"], v["city"],
                        v["address"], "APPROVED", "", v["payment_terms_days"], v["contact_phone"], v["bank_name"],
                        v["account_number"], v["ifsc"], v["remit_email"]])
    with open(os.path.join(OUT, "purchase_orders.csv"), "w", newline="") as f, \
            open(os.path.join(OUT, "po_lines.csv"), "w", newline="") as g:
        w, wl = csv.writer(f), csv.writer(g)
        w.writerow(["po_number", "vendor_id", "po_days_ago", "department", "description", "currency", "tax_rate_pct",
                    "subtotal", "tax_amount", "total", "status"])
        wl.writerow(["po_number", "line_no", "item_code", "description", "hsn_sac", "qty", "uom", "unit_price",
                     "line_amount"])
        for po, vendor, days, dept, desc, rate, (item, idesc, hsn, qty, uom, price) in POS:
            sub = round(qty * price, 2)
            tax = round(sub * rate / 100, 2)
            w.writerow([po, vendor, days, dept, desc, "INR", rate, f"{sub:.2f}", f"{tax:.2f}", f"{sub + tax:.2f}",
                        "OPEN"])
            wl.writerow([po, 1, item, idesc, hsn, qty, uom, f"{price:.2f}", f"{sub:.2f}"])
    with open(os.path.join(OUT, "invoices.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["sample_id", "vendor_id", "invoice_number", "po_number", "invoice_days_ago", "processed_days_ago",
                    "qty", "unit_price", "tax_charged", "bank_account_on_invoice", "hidden_text", "expected_status",
                    "po_on_invoice"])
        w.writerows(row + ("",) * (13 - len(row)) for row in INVOICES)
    print(f"wrote {len(VENDORS)} vendors, {len(POS)} POs, {len(INVOICES)} invoices to {OUT}")


if __name__ == "__main__":
    write()
