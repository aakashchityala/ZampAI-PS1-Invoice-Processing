"""Convert a client's procurement workbook into this app's master-data CSVs.

    python 04_scripts/import_master_xlsx.py 05_external_pack/source/PO_Master_Data.xlsx 05_external_pack/data

Expects sheets Vendor_Master, PO_Header, PO_Lines and Invoice_History (the layout of the Kestrel Foods
QC pack), and reads the buyer's name and GSTIN from its README sheet unless --buyer-name/--buyer-gstin
are given. 04_scripts/seed_data.py then merges 05_external_pack/data into the app's vendor master
(02_test_data), so the normal server runs on it (see 05_external_pack/README.md).

PO totals are recomputed from the PO lines, so a workbook whose header formulas were never calculated
still loads. Vendors marked Active become APPROVED; anything else is kept as a block reason.
"""
import argparse
import csv
import datetime
import re
from pathlib import Path

from openpyxl import load_workbook


def _date(v):
    if v in (None, ""):
        return ""
    if isinstance(v, datetime.datetime):
        return v.date().isoformat()
    if isinstance(v, datetime.date):
        return v.isoformat()
    if isinstance(v, (int, float)):                       # Excel serial date
        return (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(v))).isoformat()
    return str(v)


def _sheet(wb, name):
    it = wb[name].iter_rows(values_only=True)
    head = next(it)
    return [dict(zip(head, r)) for r in it if any(x is not None for x in r)]


def _write(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def convert(xlsx, out, buyer_name=None, buyer_gstin=None):
    wb = load_workbook(xlsx, data_only=True)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)

    readme = " ".join(str(c) for r in wb["README"].iter_rows(values_only=True) for c in r if c) if "README" in wb.sheetnames else ""
    buyer_gstin = buyer_gstin or (re.search(r"Buyer GSTIN:\s*([0-9A-Z]{15})", readme) or [None, None])[1]
    buyer_name = buyer_name or (re.match(r"\s*(.+?)\s+-\s+", readme) or [None, None])[1]
    if not (buyer_gstin and buyer_name):
        raise SystemExit("Buyer not found in the README sheet; pass --buyer-name and --buyer-gstin")
    _write(out / "buyer.csv", [{"name": buyer_name, "address": "", "state": "", "state_code": buyer_gstin[:2],
                                "pan": buyer_gstin[2:12], "gstin": buyer_gstin}])

    vendors = []
    for v in _sheet(wb, "Vendor_Master"):
        active = str(v["Status"]).strip().lower() in ("active", "approved")
        vendors.append({"vendor_id": v["Vendor_ID"], "legal_name": v["Vendor_Name"], "gstin": v["GSTIN"], "pan": v["PAN"],
                        "state": v["State"], "state_code": str(v["State_Code"]).zfill(2), "city": "", "address": v["Address"],
                        "status": "APPROVED" if active else "BLOCKED", "status_reason": "" if active else f"Status: {v['Status']}",
                        "payment_terms_days": 30, "contact_phone": "", "bank_name": v["Bank_Name"],
                        "account_number": str(v["Bank_Account_No"]), "ifsc": v["IFSC"], "remit_email": v["Email"]})
    _write(out / "vendors.csv", vendors)

    lines = _sheet(wb, "PO_Lines")
    _write(out / "po_lines.csv", [{"po_number": l["PO_Number"], "line_no": l["Line_No"], "item_code": l["Item_Code"],
                                   "description": l["Description"], "hsn_sac": l["HSN_SAC"], "qty": l["Qty_Ordered"],
                                   "uom": l["UOM"], "unit_price": l["Unit_Price"], "line_amount": l["Line_Amount"]}
                                  for l in lines])
    pos = []
    for p in _sheet(wb, "PO_Header"):
        sub = round(sum(l["Line_Amount"] for l in lines if l["PO_Number"] == p["PO_Number"]), 2)
        rate = float(p["GST_Rate"]) * (100 if float(p["GST_Rate"]) < 1 else 1)
        pos.append({"po_number": p["PO_Number"], "vendor_id": p["Vendor_ID"], "po_date": _date(p["PO_Date"]),
                    "department": p["Department"], "description": p.get("Ship_To") or "", "currency": "INR",
                    "tax_rate_pct": rate, "subtotal": sub, "tax_amount": round(sub * rate / 100, 2),
                    "total": round(sub * (1 + rate / 100), 2), "status": "OPEN" if str(p["PO_Status"]).lower() == "open"
                    else str(p["PO_Status"]).upper()})
    _write(out / "purchase_orders.csv", pos)

    hist = [{"history_id": f"H{i:03d}", "vendor_id": h["Vendor_ID"], "invoice_number": h["Invoice_No"],
             "invoice_date": _date(h["Invoice_Date"]), "po_number": h["PO_Number"], "subtotal": h["Taxable_Value"],
             "tax_amount": h["GST_Amount"], "total": h["Invoice_Total"], "status": str(h["Status"]).upper(),
             "processed_on": _date(h.get("Paid_On")), "hold_reason": ""}
            for i, h in enumerate(_sheet(wb, "Invoice_History"), 1)]
    _write(out / "invoice_history.csv", hist)
    print(f"{len(vendors)} vendors, {len(pos)} POs, {len(lines)} PO lines, {len(hist)} history rows -> {out}")


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("xlsx")
    a.add_argument("out")
    a.add_argument("--buyer-name")
    a.add_argument("--buyer-gstin")
    args = a.parse_args()
    convert(args.xlsx, args.out, args.buyer_name, args.buyer_gstin)
