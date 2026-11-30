"""Validation, vendor and duplicate checks. All deterministic: same input, same result."""
import re
from datetime import date, timedelta

from rapidfuzz import fuzz

from .config import processing_date, rule
from .model import StageResult

GST_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_valid(g):
    if not g or not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", g):
        return False
    total = 0
    for i, ch in enumerate(g[:14]):
        v = GST_CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return GST_CHARS[(36 - total % 36) % 36] == g[14]


def inr(x):
    """1,92,694.00 (Indian grouping)."""
    if x is None:
        return "-"
    s = f"{abs(x):.2f}"
    whole, frac = s.split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups) + "," + tail
    return ("-" if x < 0 else "") + "₹" + whole + "." + frac


def tax_rate(doc):
    rates = [t.rate_percent for t in doc.tax_lines if t.rate_percent is not None]
    return round(sum(rates), 4) if rates else None


# --------------------------------------------------------------------------------------------- validation

def validate(doc, buyer, page_text=None, today=None):
    """Required fields, GSTINs, arithmetic, tax type and grounding (values really in the PDF)."""
    st = StageResult("validation")
    tol, line_tol = rule("amounts.rupee_tolerance"), rule("amounts.line_tolerance")
    is_cn = doc.document_type == "credit_note"

    if doc.document_type == "other":
        st.add("NOT_AN_INVOICE", "The document is not an invoice or credit note")
        st.summary = "Not an invoice"
        return st

    required = ["invoice_number", "invoice_date", "vendor_gstin", "total"] + (["referenced_invoice"] if is_cn else [])
    for f in required:
        if getattr(doc, f) in (None, ""):
            st.add("MISSING_FIELD", f"{f.replace('_', ' ').capitalize()} is not printed on the document", field=f)
    if not doc.lines and not is_cn:
        st.add("MISSING_FIELD", "No line items on the document", field="lines")

    # ---- date window: not in the future, not stale (the PO-date check is in PO matching)
    if doc.invoice_date:
        today = today or processing_date()
        d = date.fromisoformat(doc.invoice_date)
        if d > today + timedelta(days=rule("dates.allow_future_days")):
            st.add("DATE_IN_FUTURE", f"Dated {d:%d %b %Y}, after today ({today:%d %b %Y})", invoice_date=doc.invoice_date)
        elif (today - d).days > rule("dates.max_age_days"):
            st.add("DATE_TOO_OLD", f"Dated {d:%d %b %Y}, {(today - d).days} days ago (limit "
                                   f"{rule('dates.max_age_days')} days)", invoice_date=doc.invoice_date)

    for who, g in (("Vendor", doc.vendor_gstin), ("Buyer", doc.buyer_gstin)):
        if g and not gstin_valid(g):
            st.add("GSTIN_INVALID", f"{who} GSTIN {g} fails its check digit", gstin=g)
    if doc.buyer_gstin and doc.buyer_gstin != buyer["gstin"]:
        st.add("WRONG_BUYER", f"Billed to GSTIN {doc.buyer_gstin}, not ours ({buyer['gstin']})")

    # ---- arithmetic: each line, the lines against the subtotal, subtotal + tax against the total
    rate = tax_rate(doc)
    recomputed_lines = 0.0
    bad = []
    for i, l in enumerate(doc.lines, 1):
        if l.quantity is not None and l.unit_price is not None and l.amount is not None:
            should = round(l.quantity * l.unit_price, 2)
            recomputed_lines += should
            if abs(should - l.amount) > line_tol:
                bad.append({"line": i, "description": l.description, "quantity": l.quantity,
                            "unit_price": l.unit_price, "printed": l.amount, "should_be": should,
                            "difference": round(l.amount - should, 2)})
        elif l.amount is not None:
            recomputed_lines += l.amount
    printed_line_sum = round(sum(l.amount or 0 for l in doc.lines), 2)
    tax_total = round(sum(t.amount for t in doc.tax_lines), 2)
    data = {"line_errors": bad, "printed_line_sum": printed_line_sum, "tax_total": tax_total, "tax_rate": rate}
    if bad:
        if rate is not None and not doc.prices_include_tax:
            correct_total = round(recomputed_lines * (1 + rate / 100), 2)
        else:
            correct_total = round(recomputed_lines, 2)
        data.update(recomputed_subtotal=round(recomputed_lines, 2), recomputed_total=correct_total,
                    overbilled_by=round((doc.total or 0) - correct_total, 2))
        first = bad[0]
        st.add("VENDOR_MATH_ERROR",
               f"Line {first['line']}: {first['quantity']:g} x {inr(first['unit_price'])} = {inr(first['should_be'])}, "
               f"but {inr(first['printed'])} is printed. The invoice overbills by {inr(data['overbilled_by'])}",
               lines=bad, recomputed_total=correct_total, overbilled_by=data["overbilled_by"])
    if doc.lines and doc.total is not None:
        base = doc.total if doc.prices_include_tax else doc.subtotal
        if base is not None and abs(printed_line_sum - base) > tol and not bad:
            st.add("VENDOR_MATH_ERROR", f"Lines add up to {inr(printed_line_sum)} but "
                                        f"{'the total' if doc.prices_include_tax else 'the subtotal'} is {inr(base)}")
    if not doc.prices_include_tax and doc.subtotal is not None and doc.total is not None and doc.tax_lines:
        if abs(doc.subtotal + tax_total - doc.total) > tol:
            st.add("VENDOR_MATH_ERROR", f"Subtotal {inr(doc.subtotal)} + tax {inr(tax_total)} does not equal "
                                        f"the total {inr(doc.total)}")
        elif rate is not None and abs(doc.subtotal * rate / 100 - tax_total) > tol:
            st.add("TAX_MISCALCULATED", f"Tax {inr(tax_total)} is not {rate:g}% of {inr(doc.subtotal)}")
    if doc.prices_include_tax and rate and doc.total is not None and doc.tax_lines:
        implied = round(doc.total - doc.total / (1 + rate / 100), 2)
        if abs(implied - tax_total) > tol:
            st.add("TAX_MISCALCULATED", f"Included tax {inr(tax_total)} does not match {rate:g}% of {inr(doc.total)}")
        data["taxable_value"] = round(doc.total - tax_total, 2)

    # ---- tax type must follow the place of supply (credit notes mirror the invoice they reverse)
    if not is_cn and doc.tax_lines and doc.vendor_gstin and len(doc.vendor_gstin) >= 2:
        heads = {t.tax_type for t in doc.tax_lines}
        # Place of supply follows the buyer printed on the invoice; fall back to ours if none is printed.
        buyer_state = doc.buyer_gstin[:2] if doc.buyer_gstin and len(doc.buyer_gstin) >= 2 else buyer["state_code"]
        intra = doc.vendor_gstin[:2] == buyer_state
        expected = {"CGST", "SGST"} if intra else {"IGST"}
        if heads != expected:
            st.add("WRONG_TAX_TYPE", f"{'Intra' if intra else 'Inter'}-state supply should carry "
                                     f"{' + '.join(sorted(expected))}, but the invoice charges {' + '.join(sorted(heads))}")

    # ---- grounding: key values must literally appear in the PDF's text (digital PDFs only)
    if page_text is not None:
        flat = re.sub(r"[,\s]", "", page_text).upper()
        checks = {"invoice number": doc.invoice_number, "vendor GSTIN": doc.vendor_gstin}
        missing = [k for k, v in checks.items() if v and re.sub(r"\s", "", v).upper() not in flat]
        if doc.total is not None and f"{doc.total:.2f}" not in flat:
            missing.append("total")
        for k in missing:
            st.add("NOT_GROUNDED", f"The extracted {k} does not appear in the document's text", field=k)
        data["grounded"] = not missing

    st.data = data
    st.summary = ("All required fields present, arithmetic and tax check out" if not st.findings else
                  "; ".join(f.message for f in st.findings[:2]))
    return st


# --------------------------------------------------------------------------------------------- vendor

def check_vendor(doc, store):
    st = StageResult("vendor")
    vendors = store.vendors()
    v = next((x for x in vendors if doc.vendor_gstin and x["gstin"] == doc.vendor_gstin), None)
    if v is None:
        best = max(vendors, key=lambda x: fuzz.token_set_ratio((doc.vendor_name or "").lower(), x["legal_name"].lower()))
        score = fuzz.token_set_ratio((doc.vendor_name or "").lower(), best["legal_name"].lower())
        if score >= rule("matching.vendor_name_score"):
            st.add("VENDOR_GSTIN_MISMATCH", f"Name matches {best['legal_name']} but GSTIN {doc.vendor_gstin} is "
                                            f"not theirs ({best['gstin']})", vendor_id=best["vendor_id"])
        else:
            st.add("VENDOR_UNKNOWN", f"No vendor with GSTIN {doc.vendor_gstin} or a similar name")
        st.summary = st.findings[0].message
        return st

    st.data = {"vendor_id": v["vendor_id"], "legal_name": v["legal_name"], "status": v["status"],
               "payment_terms_days": v["payment_terms_days"], "contact_phone": v["contact_phone"], "remit_email": v["remit_email"]}
    if v["status"] != "APPROVED":
        st.add("VENDOR_BLOCKED", f"{v['legal_name']} is {v['status'].lower()}: {v['status_reason']}")
    if doc.bank and doc.bank.account_number:
        acct = re.sub(r"\s", "", doc.bank.account_number)
        if acct != v["account_number"] or (doc.bank.ifsc and doc.bank.ifsc.upper() != v["ifsc"].upper()):
            st.add("BANK_MISMATCH",
                   f"Invoice asks for payment to {doc.bank.bank_name or 'a bank'} a/c ending {acct[-4:]}, "
                   f"but the vendor master has {v['bank_name']} a/c ending {v['account_number'][-4:]}",
                   invoice_bank={"bank": doc.bank.bank_name, "account_last4": acct[-4:], "ifsc": doc.bank.ifsc},
                   master_bank={"bank": v["bank_name"], "account_last4": v["account_number"][-4:], "ifsc": v["ifsc"]},
                   remit_email_on_invoice=doc.remit_email, remit_email_in_master=v["remit_email"],
                   verify_by_phone=v["contact_phone"])
    st.summary = (f"{v['legal_name']} ({v['vendor_id']}): approved vendor, bank details match"
                  if not st.findings else "; ".join(f.message for f in st.findings))
    return st


# --------------------------------------------------------------------------------------------- duplicates

def _loose(num):
    """INV/2026/0457 and INV-2026-457 compare equal: letters and digits only, no leading zeros."""
    s = re.sub(r"\d+", lambda m: str(int(m.group())), (num or "").upper())   # zeros first, per number group
    return re.sub(r"[^A-Z0-9]", "", s)                                      # then drop separators


# A re-issued copy often only gains a suffix: PFMS/1182/R, INV-77-REV2, 0457 DUPLICATE. A bare trailing
# letter needs a separator before it, so a real number like INV1234R is left alone.
_REISSUE = re.compile(r"(?:[\s/\-_.]+(?:R|REV|REVISED|DUP|DUPLICATE|COPY)\d*|(?:REV|REVISED)\d*)$")


def _base(num):
    return _REISSUE.sub("", (num or "").upper().strip())


def check_duplicates(doc, vendor_id, store):
    st = StageResult("duplicates")
    window = rule("duplicates.same_amount_window_days")
    tol = rule("amounts.rupee_tolerance")
    earlier = store.vendor_documents(vendor_id, document_type=doc.document_type)
    raw = re.sub(r"\s", "", (doc.invoice_number or "")).upper()
    for e in earlier:
        e_raw = re.sub(r"\s", "", e["invoice_number"] or "").upper()
        info = {"invoice_number": e["invoice_number"], "invoice_date": e["invoice_date"], "total": e["total"],
                "status": e["status"]}
        if raw and e_raw == raw:
            st.add("DUPLICATE_EXACT", f"{e['invoice_number']} was already received ({e['status'].lower()})", earlier=info)
            break
        if raw and _loose(e_raw) == _loose(raw):
            st.add("DUPLICATE_SUSPECTED", f"{doc.invoice_number} matches earlier {e['invoice_number']} once separators "
                                          f"and leading zeros are ignored ({e['status'].lower()}, {inr(e['total'])})",
                   earlier=info, reason="number")
            break
        if raw and _base(raw) != raw and _loose(_base(raw)) == _loose(_base(e_raw)):
            st.add("DUPLICATE_SUSPECTED", f"{doc.invoice_number} looks like a re-issue of earlier {e['invoice_number']} "
                                          f"(suffix ignored; {e['status'].lower()}, {inr(e['total'])})",
                   earlier=info, reason="reissue_suffix")
            break
        if doc.total is not None and e["total"] is not None and abs(doc.total - e["total"]) <= tol and \
                doc.invoice_date and e["invoice_date"]:
            days = abs((date.fromisoformat(doc.invoice_date) - date.fromisoformat(e["invoice_date"])).days)
            if days <= window:
                when = "dated the same day" if days == 0 else f"dated {days} day(s) apart"
                st.add("DUPLICATE_SUSPECTED", f"Same amount {inr(doc.total)} as {e['invoice_number']}, {when} "
                                              f"({e['status'].lower()})", earlier=info, reason="amount_and_date")
                break
    st.data = {"compared_with": len(earlier)}
    st.summary = (f"No duplicate among {len(earlier)} earlier document(s) from this vendor" if not st.findings
                  else st.findings[0].message)
    return st
