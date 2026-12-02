"""Raising a purchase order from the app (standing in for procurement / the ERP in the demo).

Invoices are matched against POs, so a PO is checked before it is saved: an approved vendor, real lines and a
GST rate GST uses. Line amounts, tax and total are computed here, never taken from the browser. The tax type
(CGST + SGST or IGST) is not stored: invoices are checked against the vendor's state, as for every PO.
"""
import re
from datetime import date

from .rules.config import processing_date

GST_RATES = (0, 5, 12, 18, 28)
MAX_LINES = 20


class POError(ValueError):
    def __init__(self, errors):
        super().__init__("; ".join(errors.values()))
        self.errors = errors                    # field (or "lines.N.field") -> message


def _num(v):
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def next_number(existing, today=None):
    """PO-2026-0205 after PO-2026-0204: one past the highest of this year's numbers."""
    year = (today or processing_date()).year
    nums = [int(m.group(1)) for p in existing if (m := re.fullmatch(rf"PO-{year}-(\d+)", p, re.I))]
    return f"PO-{year}-{max(nums, default=0) + 1:04d}"


def clean(raw, store, editing=None):
    """Return (po row, line rows) to save, or raise POError listing every problem at once.
    editing: the number of the PO being edited (its number stays; everything else is checked as new)."""
    e = {}
    today = processing_date()
    existing = [r[0] for r in store.conn.execute("SELECT po_number FROM purchase_orders")]

    vendor = store.vendor(str(raw.get("vendor_id") or "").strip())
    if not vendor:
        e["vendor_id"] = "Choose a vendor from the vendor master"
    elif vendor["status"] != "APPROVED":
        e["vendor_id"] = f"{vendor['legal_name']} is blocked: {vendor['status_reason'] or 'no reason given'}"

    number = editing or str(raw.get("po_number") or "").strip().upper() or next_number(existing, today)
    if editing:
        pass
    elif not re.fullmatch(r"[A-Z0-9][A-Z0-9/-]{3,24}", number):
        e["po_number"] = "Use letters, digits, - or / (4 to 25 characters)"
    elif number in {p.upper() for p in existing}:
        e["po_number"] = f"{number} already exists"

    try:
        po_date = date.fromisoformat(str(raw.get("po_date") or today.isoformat()))
        if po_date > today:
            e["po_date"] = "A PO can't be dated in the future"
    except ValueError:
        po_date, e["po_date"] = today, "Enter a valid date"

    department = str(raw.get("department") or "").strip()
    if len(department) < 2:
        e["department"] = "Enter the department that ordered it"
    description = str(raw.get("description") or "").strip()
    if len(description) < 3:
        e["description"] = "Say what the PO is for"

    rate = _num(raw.get("tax_rate_pct"))
    if rate not in GST_RATES:
        e["tax_rate_pct"] = "GST rate must be 0, 5, 12, 18 or 28%"

    lines, raw_lines = [], raw.get("lines") or []
    if not raw_lines:
        e["lines"] = "Add at least one line"
    if len(raw_lines) > MAX_LINES:
        e["lines"] = f"At most {MAX_LINES} lines"
    for i, ln in enumerate(raw_lines[:MAX_LINES]):
        desc = str(ln.get("description") or "").strip()
        hsn = str(ln.get("hsn_sac") or "").strip()
        uom = str(ln.get("uom") or "").strip().upper()
        qty, price = _num(ln.get("qty")), _num(ln.get("unit_price"))
        if len(desc) < 3:
            e[f"lines.{i}.description"] = "Describe the item"
        if not re.fullmatch(r"\d{4}|\d{6}|\d{8}", hsn):
            e[f"lines.{i}.hsn_sac"] = "HSN/SAC is 4, 6 or 8 digits"
        if not qty or qty <= 0:
            e[f"lines.{i}.qty"] = "More than 0"
        if not uom or len(uom) > 8:
            e[f"lines.{i}.uom"] = "e.g. NOS, KG"
        if not price or price <= 0:
            e[f"lines.{i}.unit_price"] = "More than 0"
        lines.append({"line_no": i + 1, "item_code": str(ln.get("item_code") or "").strip()[:20] or f"L{i + 1}",
                      "description": desc, "hsn_sac": hsn, "qty": qty, "uom": uom, "unit_price": price,
                      "line_amount": round((qty or 0) * (price or 0), 2)})

    if e:
        raise POError(e)
    subtotal = round(sum(l["line_amount"] for l in lines), 2)
    tax = round(subtotal * rate / 100, 2)
    po = {"po_number": number, "vendor_id": vendor["vendor_id"], "po_date": po_date.isoformat(),
          "department": department, "description": description, "currency": "INR", "tax_rate_pct": rate,
          "subtotal": subtotal, "tax_amount": tax, "total": round(subtotal + tax, 2), "status": "OPEN"}
    return po, lines


def describe_changes(old, new, old_lines, new_lines):
    """Plain words for the log: "date 2026-12-02 → 2026-11-28; line 1 rate 2450 → 2540"."""
    out = []
    for k, label in (("vendor_id", "vendor"), ("po_date", "date"), ("department", "department"),
                     ("description", "description"), ("tax_rate_pct", "GST rate")):
        if str(old[k]) != str(new[k]):
            out.append(f"{label} {old[k]} → {new[k]}")
    for i in range(max(len(old_lines), len(new_lines))):
        a = old_lines[i] if i < len(old_lines) else None
        b = new_lines[i] if i < len(new_lines) else None
        if a is None:
            out.append(f"line {i + 1} added")
        elif b is None:
            out.append(f"line {i + 1} removed")
        else:
            for k, label in (("description", "item"), ("hsn_sac", "HSN"), ("qty", "qty"), ("uom", "unit"),
                             ("unit_price", "rate")):
                if str(a[k]) != str(b[k]) and not (isinstance(a[k], (int, float)) and float(a[k]) == float(b[k] or 0)):
                    out.append(f"line {i + 1} {label} {a[k]:g} → {b[k]:g}" if k in ("qty", "unit_price")
                               else f"line {i + 1} {label} {a[k]} → {b[k]}")
    if round(old["total"], 2) != round(new["total"], 2):
        out.append(f"total {old['total']:.2f} → {new['total']:.2f}")
    return out
