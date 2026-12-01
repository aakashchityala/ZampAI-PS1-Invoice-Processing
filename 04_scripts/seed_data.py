import csv
import os
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "02_test_data")
# Kestrel's own master data from the QC pack, merged in so one vendor master serves every test invoice.
PACK_DATA = os.path.join(ROOT, "05_external_pack", "data")

GST_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin(state_code, pan):
    base = f"{state_code}{pan}1Z"
    total = 0
    for i, ch in enumerate(base):
        v = GST_CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return base + GST_CHARS[(36 - total % 36) % 36]


def gstin_is_valid(g):
    return len(g) == 15 and gstin(g[:2], g[2:12]) == g


BUYER = {
    "name": "Kestrel Foods Pvt Ltd",
    "address": "Plot 14, KIADB Industrial Area, Bommasandra, Bengaluru, Karnataka 560099",
    "state": "Karnataka",
    "state_code": "29",
    "pan": "AAKCK4821M",
}
BUYER["gstin"] = gstin(BUYER["state_code"], BUYER["pan"])

VENDORS = [
    dict(vendor_id="V101", contact_phone="+91-80-45120342", legal_name="Apex Office Supplies Pvt Ltd", pan="AAKCA3104M", state="Karnataka", state_code="29",
         city="Bengaluru", address="No. 42, 3rd Main, Peenya Industrial Area Phase II, Bengaluru 560058", status="APPROVED", status_reason="",
         payment_terms_days=30, bank_name="HDFC Bank", account_number="50200041873316", ifsc="HDFC0000452",
         remit_email="accounts@apexoffice.example"),
    dict(vendor_id="V102", contact_phone="+91-124-4091877", legal_name="Bharat Logistics Solutions LLP", pan="AAJFB7720Q", state="Haryana", state_code="06",
         city="Gurugram", address="Plot 88, Sector 37, Gurugram, Haryana 122001", status="APPROVED", status_reason="",
         payment_terms_days=45, bank_name="ICICI Bank", account_number="629705501142", ifsc="ICIC0006297",
         remit_email="billing@bharatlogistics.example"),
    dict(vendor_id="V103", contact_phone="+91-80-41552209", legal_name="CloudNine IT Services Private Limited", pan="AAFCC9051H", state="Karnataka",
         state_code="29", city="Bengaluru", address="4th Floor, Prestige Tech Park, Outer Ring Road, Bengaluru 560103",
         status="APPROVED", status_reason="", payment_terms_days=30, bank_name="Axis Bank",
         account_number="921020044817530", ifsc="UTIB0002210", remit_email="ar@cloudnineit.example"),
    dict(vendor_id="V104", contact_phone="+91-20-67114580", legal_name="Deccan Packaging Industries", pan="AAHFD2268B", state="Maharashtra", state_code="27",
         city="Pune", address="Gat No. 112, Chakan MIDC Phase II, Pune 410501", status="APPROVED", status_reason="",
         payment_terms_days=30, bank_name="Bank of Maharashtra", account_number="60381127745", ifsc="MAHB0001376",
         remit_email="accounts@deccanpack.example"),
    dict(vendor_id="V105", contact_phone="+91-80-40568812", legal_name="Evergreen Facility Management Pvt Ltd", pan="AABCE6619R", state="Karnataka",
         state_code="29", city="Bengaluru", address="12, 80 Feet Road, Koramangala 4th Block, Bengaluru 560034", status="APPROVED",
         status_reason="", payment_terms_days=15, bank_name="Kotak Mahindra Bank", account_number="3612448790",
         ifsc="KKBK0000188", remit_email="finance@evergreenfm.example"),
    dict(vendor_id="V106", contact_phone="+91-120-4256631", legal_name="Fortune Printing Press", pan="AAGFF4410K", state="Uttar Pradesh", state_code="09",
         city="Noida", address="C-21, Sector 63, Noida, Uttar Pradesh 201301", status="APPROVED", status_reason="",
         payment_terms_days=30, bank_name="Punjab National Bank", account_number="0187002100045521",
         ifsc="PUNB0018700", remit_email="accounts@fortuneprint.example"),
    dict(vendor_id="V107", contact_phone="+91-80-26443019", legal_name="Greenleaf Pantry Supplies", pan="ABBFG1187C", state="Karnataka", state_code="29",
         city="Bengaluru", address="Shop 7, Jayanagar 3rd Block Market, Bengaluru 560011", status="APPROVED", status_reason="",
         payment_terms_days=15, bank_name="State Bank of India", account_number="39221864015", ifsc="SBIN0001536",
         remit_email="orders@greenleafpantry.example"),
    dict(vendor_id="V108", contact_phone="+91-80-45879023", legal_name="Horizon Electricals & Lighting Pvt Ltd", pan="AACCH5532P", state="Karnataka",
         state_code="29", city="Bengaluru", address="A-9, Electronic City Phase II, Bengaluru 560100",
         status="APPROVED", status_reason="", payment_terms_days=30, bank_name="Yes Bank",
         account_number="018763300004412", ifsc="YESB0000187", remit_email="accounts@horizonelectricals.example"),
    dict(vendor_id="V109", contact_phone="+91-129-4127756", legal_name="Indus Security Services Pvt Ltd", pan="AADCI8843L", state="Haryana",
         state_code="06", city="Faridabad", address="SCO 31, Sector 16, Faridabad, Haryana 121002", status="BLOCKED",
         status_reason="KYC documents expired on 2026-09-30; renewal not received", payment_terms_days=30,
         bank_name="Canara Bank", account_number="2716101009934", ifsc="CNRB0002716",
         remit_email="accounts@indussecurity.example"),
    dict(vendor_id="V110", contact_phone="+91-291-2740318", legal_name="Jupiter Furniture Works", pan="AAIFJ6075D", state="Rajasthan", state_code="08",
         city="Jodhpur", address="E-118, Basni Industrial Area Phase II, Jodhpur 342005", status="APPROVED",
         status_reason="", payment_terms_days=45, bank_name="Bank of Baroda", account_number="27390200001184",
         ifsc="BARB0BASNIX", remit_email="accounts@jupiterfurniture.example"),
]
for v in VENDORS:
    v["gstin"] = gstin(v["state_code"], v["pan"])

# (po_number, vendor_id, po_date, department, description, tax_rate, status, lines)
# lines: (item_code, description, hsn_sac, qty, uom, unit_price)
POS = [
    ("PO-2026-0101", "V101", "2026-11-03", "Admin", "Office consumables, Nov 2026", 18, "OPEN", [
        ("OS-A4-80", "A4 copier paper 80 GSM (500 sheets/ream)", "4802", 80, "REAM", 285.00),
        ("OS-TNR-26A", "Toner cartridge, HP 26A compatible", "8443", 12, "NOS", 3450.00),
        ("OS-STK-01", "Stationery kit (pens, notepads, folders)", "4820", 40, "KIT", 520.00),
    ]),
    ("PO-2026-0102", "V102", "2026-09-01", "Supply Chain", "Dedicated truck, Bengaluru-Hosur-Chennai lane, Sep-Nov 2026",
     18, "OPEN", [
        ("LG-DTL-M", "Dedicated 20ft truck, monthly contract, Bengaluru-Hosur-Chennai lane", "996511", 3, "MONTH", 120000.00),
    ]),
    ("PO-2026-0103", "V103", "2026-10-01", "IT", "IT infrastructure support FY26-27", 18, "OPEN", [
        ("IT-AMC-NW", "Network AMC, annual (switches, Wi-Fi, LAN)", "998713", 1, "LOT", 180000.00),
        ("IT-FW-SUB", "Firewall subscription renewal, 1 year", "998713", 1, "LOT", 95000.00),
        ("IT-ONS-V", "On-site engineer support visit", "998713", 10, "VISIT", 4500.00),
    ]),
    ("PO-2026-0104", "V104", "2026-11-05", "Warehouse", "Packaging material, Nov 2026", 18, "OPEN", [
        ("PK-BOX-3P", "Corrugated box 3-ply, 18x12x10 in", "4819", 5000, "NOS", 18.50),
        ("PK-BUB-50", "Bubble wrap roll, 1m x 50m", "3920", 60, "ROLL", 850.00),
        ("PK-TAPE-B", "BOPP packing tape, 48mm x 65m", "3919", 400, "NOS", 45.00),
    ]),
    ("PO-2026-0105", "V105", "2026-11-01", "Admin", "Housekeeping and pest control, Nov 2026", 18, "OPEN", [
        ("FM-HK-M", "Housekeeping services, Bommasandra head office, monthly", "998533", 1, "MONTH", 210000.00),
        ("FM-PC-M", "Pest control treatment, monthly", "998531", 1, "MONTH", 18000.00),
    ]),
    ("PO-2026-0106", "V106", "2026-10-20", "Marketing", "Diwali campaign print collateral (two print runs)", 18, "OPEN", [
        ("PR-BRO-A4", "A4 tri-fold brochure, 170 GSM, 4-colour", "4911", 20000, "NOS", 6.20),
        ("PR-VC-100", "Visiting cards, box of 100", "4911", 100, "BOX", 350.00),
        ("PR-STD-RU", "Roll-up standee 3x6 ft with stand", "4911", 16, "NOS", 2250.00),
    ]),
    ("PO-2026-0107", "V107", "2026-11-01", "Admin", "Pantry supplies, Nov 2026", 5, "CLOSED", [
        ("PT-TC-LOT", "Tea, coffee and sugar, monthly lot", "0902", 1, "LOT", 18000.00),
        ("PT-SNK-LOT", "Packaged snacks, monthly lot", "1905", 1, "LOT", 24000.00),
    ]),
    ("PO-2026-0108", "V108", "2026-10-28", "Admin", "LED panel lighting retrofit, Bommasandra head office", 18, "OPEN", [
        ("EL-LED-2X2", "LED panel light 2x2 ft, 36W, cool white", "9405", 120, "NOS", 1150.00),
        ("EL-INST-01", "Installation and dismantling of old fittings", "995461", 1, "LOT", 24000.00),
    ]),
    ("PO-2026-0109", "V110", "2026-11-10", "Admin", "Ergonomic chairs for new floor", 18, "OPEN", [
        ("FN-CHR-ERG", "Ergonomic mesh chair with lumbar support", "9401", 25, "NOS", 8900.00),
    ]),
    ("PO-2026-0110", "V109", "2026-11-01", "Admin", "Security guard services, Nov 2026", 18, "OPEN", [
        ("SC-GRD-M", "Security guards (6 guards, 24x7), monthly", "998525", 1, "MONTH", 145000.00),
    ]),
    ("PO-2026-0111", "V101", "2026-11-06", "IT", "Desk accessories for new joiners", 18, "OPEN", [
        ("OS-MON-STD", "Adjustable monitor stand", "9403", 30, "NOS", 1800.00),
        ("OS-KBM-01", "Wireless keyboard and mouse combo", "8471", 30, "NOS", 1250.00),
    ]),
    ("PO-2026-0112", "V107", "2026-11-25", "Admin", "Pantry supplies, Dec 2026", 5, "OPEN", [
        ("PT-TC-LOT", "Tea, coffee and sugar, monthly lot", "0902", 1, "LOT", 18000.00),
        ("PT-SNK-LOT", "Packaged snacks, monthly lot", "1905", 1, "LOT", 24000.00),
    ]),
    ("PO-2026-0113", "V108", "2026-11-12", "Admin", "DG set wiring and panel upgrade", 18, "OPEN", [
        ("EL-DG-WIR", "DG set wiring, changeover panel upgrade", "995461", 1, "LOT", 88000.00),
    ]),
    ("PO-2026-0114", "V103", "2026-08-12", "IT", "Laptops for engineering team", 18, "CLOSED", [
        ("IT-LAP-14", "14-inch laptop, i7, 16GB, 512GB SSD", "8471", 10, "NOS", 62000.00),
    ]),
    ("PO-2026-0115", "V104", "2026-10-15", "Warehouse", "Stretch film for pallets", 18, "OPEN", [
        ("PK-STR-23", "Stretch film roll, 23 micron, 500mm", "3920", 200, "ROLL", 380.00),
    ]),
]

# Prior invoices already in the AP system. Only APPROVED and PAID consume PO balance; ON_HOLD does not.
HISTORY = [
    dict(history_id="H101", vendor_id="V106", invoice_number="FPP/2026/0457", invoice_date="2026-11-10",
         po_number="PO-2026-0106", subtotal=97500.00, tax_amount=17550.00, total=115050.00, status="APPROVED",
         processed_on="2026-11-14"),
    dict(history_id="H102", vendor_id="V103", invoice_number="CNS/INV/2026/1188", invoice_date="2026-08-30",
         po_number="PO-2026-0114", subtotal=620000.00, tax_amount=111600.00, total=731600.00, status="PAID",
         processed_on="2026-09-04"),
    dict(history_id="H103", vendor_id="V107", invoice_number="GPS-1021", invoice_date="2026-11-04",
         po_number="PO-2026-0107", subtotal=42000.00, tax_amount=2100.00, total=44100.00, status="PAID",
         processed_on="2026-11-06"),
    dict(history_id="H104", vendor_id="V104", invoice_number="DPI/26-27/0911", invoice_date="2026-10-29",
         po_number="PO-2026-0115", subtotal=38000.00, tax_amount=6840.00, total=44840.00, status="APPROVED",
         processed_on="2026-11-02"),
    dict(history_id="H105", vendor_id="V108", invoice_number="HEL/1126/0081", invoice_date="2026-11-16",
         po_number="PO-2026-0113", subtotal=88000.00, tax_amount=15840.00, total=103840.00, status="ON_HOLD",
         processed_on="2026-11-18", hold_reason="WRONG_TAX_TYPE: IGST charged on an intra-state (Karnataka to Karnataka) supply"),
]


def po_totals(po):
    sub = round(sum(q * p for _, _, _, q, _, p in po[7]), 2)
    tax = round(sub * po[5] / 100, 2)
    return sub, tax, round(sub + tax, 2)


def _pack_rows(name):
    with open(os.path.join(PACK_DATA, name), newline="") as f:
        return list(csv.DictReader(f))


def write_all():
    """Kestrel's single vendor master: the test-invoice vendors (V101+) plus the QC pack's own (V001+)."""
    os.makedirs(OUT, exist_ok=True)
    for v in VENDORS:
        assert gstin_is_valid(v["gstin"]), v
    assert gstin_is_valid(BUYER["gstin"])

    vcols = ["vendor_id", "legal_name", "gstin", "pan", "state", "state_code", "city", "address", "status",
             "status_reason", "payment_terms_days", "contact_phone", "bank_name", "account_number", "ifsc", "remit_email"]
    with open(os.path.join(OUT, "vendors.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=vcols)
        w.writeheader()
        for v in VENDORS:
            w.writerow({k: v[k] for k in vcols})
        w.writerows(_pack_rows("vendors.csv"))

    with open(os.path.join(OUT, "purchase_orders.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["po_number", "vendor_id", "po_date", "department", "description", "currency", "tax_rate_pct",
                    "subtotal", "tax_amount", "total", "status"])
        for po in POS:
            sub, tax, tot = po_totals(po)
            w.writerow([po[0], po[1], po[2], po[3], po[4], "INR", po[5], f"{sub:.2f}", f"{tax:.2f}", f"{tot:.2f}",
                        po[6]])
        w.writerows(list(r.values()) for r in _pack_rows("purchase_orders.csv"))

    with open(os.path.join(OUT, "po_lines.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["po_number", "line_no", "item_code", "description", "hsn_sac", "qty", "uom", "unit_price",
                    "line_amount"])
        for po in POS:
            for i, (code, desc, hsn, q, uom, p) in enumerate(po[7], 1):
                w.writerow([po[0], i, code, desc, hsn, q, uom, f"{p:.2f}", f"{q * p:.2f}"])
        w.writerows(list(r.values()) for r in _pack_rows("po_lines.csv"))

    hcols = ["history_id", "vendor_id", "invoice_number", "invoice_date", "po_number", "subtotal", "tax_amount",
             "total", "status", "processed_on", "hold_reason"]
    with open(os.path.join(OUT, "invoice_history.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=hcols)
        w.writeheader()
        for h in HISTORY:
            w.writerow({k: (f"{h.get(k, ''):.2f}" if isinstance(h.get(k), float) else h.get(k, "")) for k in hcols})
        w.writerows(_pack_rows("invoice_history.csv"))

    with open(os.path.join(OUT, "buyer.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(BUYER.keys()))
        w.writeheader()
        w.writerow(BUYER)


if __name__ == "__main__":
    write_all()
    print("Seed data written to", OUT)
