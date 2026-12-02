"""PO matching, reconciliation and credit notes.

Lines are matched to PO lines by description similarity (rapidfuzz token_set_ratio), with a lower
bar when the unit price is identical. Amounts are compared with the PO's REMAINING balance (its
total minus approved invoices), so split billing and over-billing are caught across invoices.
"""
from rapidfuzz import fuzz

from .checks import inr, tax_rate
from .config import rule
from .model import INFO, REJECT, REVIEW, StageResult, band

_SEV_ORDER = {INFO: 0, REVIEW: 1, REJECT: 2}


def _price_excl(line, rate, inclusive):
    if line.unit_price is None:
        return None
    return round(line.unit_price / (1 + rate / 100), 2) if inclusive and rate else line.unit_price


def _amount_excl(line, rate, inclusive):
    if line.amount is None:
        return 0.0
    return line.amount / (1 + rate / 100) if inclusive and rate else line.amount


def _same_price(a, b):
    return a is not None and b is not None and b != 0 and abs(a - b) / b <= 0.005


def match_lines(doc, pos, rate):
    """Best PO line for each invoice line across the given POs. Returns one entry per invoice line."""
    hi, lo = rule("matching.line_match_score"), rule("matching.line_match_score_same_price")
    out = []
    for i, l in enumerate(doc.lines):
        price = _price_excl(l, rate, doc.prices_include_tax)
        cands = []
        for po in pos:
            for pl in po["lines"]:
                score = fuzz.token_set_ratio(l.description.lower(), pl["description"].lower())
                same = _same_price(price, pl["unit_price"])
                if score >= hi or (score >= lo and same):
                    cands.append((score, same, po["po_number"], pl))
        cands.sort(key=lambda c: (c[0], c[1]), reverse=True)
        entry = {"index": i, "description": l.description, "quantity": l.quantity, "unit_price_excl": price,
                 "amount_excl": round(_amount_excl(l, rate, doc.prices_include_tax), 2), "match": None,
                 "ambiguous_with": None}
        if cands:
            best = cands[0]
            entry["match"] = {"po_number": best[2], "line_no": best[3]["line_no"], "description": best[3]["description"],
                              "po_qty": best[3]["qty"], "po_unit_price": best[3]["unit_price"], "score": round(best[0], 1)}
            if len(cands) > 1 and cands[1][2] != best[2] and abs(cands[1][0] - best[0]) < 3 and cands[1][1] == best[1]:
                entry["ambiguous_with"] = cands[1][2]
        out.append(entry)
    return out


# --------------------------------------------------------------------------------------------- PO match

def match_po(doc, vendor_id, store, linked_po=None):
    """linked_po: a PO a reviewer chose for a held invoice. It replaces what the invoice quotes, but goes through
    exactly the same checks: the person picks the PO, the rules still decide whether the invoice fits it."""
    st = StageResult("po_match")
    rate = tax_rate(doc)
    valid = []
    refs = [linked_po] if linked_po else doc.po_references
    if refs:
        for ref in refs:
            po = store.po(ref)
            if po is None:
                st.add("PO_NOT_FOUND", f"{ref} does not exist")
            elif po["vendor_id"] != vendor_id:
                st.add("PO_VENDOR_MISMATCH", f"{ref} belongs to a different vendor")
            elif po["status"] != "OPEN":
                st.add("PO_CLOSED", f"{ref} is {po['status'].lower()}")
            else:
                valid.append(po)
        how = "linked by a reviewer" if linked_po else "stated on invoice"
    else:
        valid, how = _infer_po(doc, vendor_id, store, rate, st)

    if not valid:
        st.data = {"pos": [], "lines": [], "how": how}
        st.summary = st.findings[0].message if st.findings else "No PO to match"
        return st

    for po in valid:
        if doc.invoice_date and po.get("po_date") and doc.invoice_date < po["po_date"]:
            st.add("DATE_BEFORE_PO", f"Invoice dated {doc.invoice_date}, before {po['po_number']} was raised "
                                     f"({po['po_date']})", po_number=po["po_number"], po_date=po["po_date"])
    lines = match_lines(doc, valid, rate)
    if len(valid) > 1:
        amb = [l for l in lines if l["ambiguous_with"]]
        for l in amb:
            st.add("ALLOCATION_AMBIGUOUS", f"\"{l['description']}\" fits both {l['match']['po_number']} and "
                                           f"{l['ambiguous_with']}")
        if not amb and all(l["match"] for l in lines):
            per = {}
            for l in lines:
                per.setdefault(l["match"]["po_number"], []).append(l["index"] + 1)
            st.add("MULTI_PO_ALLOCATED", "Lines allocated: " + "; ".join(
                f"{po} gets line(s) {', '.join(map(str, idx))}" for po, idx in per.items()))
    st.data = {"pos": [{k: p[k] for k in ("po_number", "po_date", "total", "consumed", "remaining", "tax_rate_pct",
                                         "description")}
                       | {"lines": p["lines"]} for p in valid], "lines": lines, "how": how, "tax_rate": rate}
    names = ", ".join(p["po_number"] for p in valid)
    st.summary = (f"{names} ({how})" if not [f for f in st.findings if f.severity != INFO]
                  else "; ".join(f.message for f in st.findings[:2]))
    return st


def _infer_po(doc, vendor_id, store, rate, st):
    """No PO number printed: find the open PO of this vendor that fits the amount and the items."""
    approve_pct = rule("tolerance.approve_up_to_pct")
    min_fit = rule("matching.inferred_po_description_score")
    scored = []
    for po in store.open_pos_for_vendor(vendor_id):
        fit = 0.0
        if doc.lines and po["lines"]:
            fit = sum(max(fuzz.token_set_ratio(l.description.lower(), pl["description"].lower()) for pl in po["lines"])
                      for l in doc.lines) / len(doc.lines)
        amount_ok = doc.total is not None and po["remaining"] > 0 and doc.total <= po["remaining"] * (1 + approve_pct / 100)
        scored.append({"po_number": po["po_number"], "description_fit": round(fit, 1), "amount_fits": amount_ok,
                       "remaining": po["remaining"], "po": po})
    passing = [s for s in scored if s["amount_fits"] and s["description_fit"] >= min_fit]
    passing.sort(key=lambda s: s["description_fit"], reverse=True)
    cands = [{k: v for k, v in s.items() if k != "po"} for s in scored]
    if len(passing) == 1 or (len(passing) > 1 and passing[0]["description_fit"] - passing[1]["description_fit"] >= 15):
        p = passing[0]
        st.add("PO_INFERRED", f"No PO number printed; {p['po_number']} identified from vendor, amount and items "
                              f"(item match {p['description_fit']:.0f}/100)", candidates=cands)
        return [p["po"]], "inferred"
    if passing:
        st.add("PO_AMBIGUOUS", f"No PO number printed and {len(passing)} open POs could fit", candidates=cands)
    else:
        st.add("PO_NOT_IDENTIFIED", "No PO number printed and no open PO of this vendor fits", candidates=cands)
    return [], "inferred"


# --------------------------------------------------------------------------------------------- reconciliation

def reconcile(doc, match):
    """Compare prices, quantities and amounts with the matched PO(s)' remaining balance."""
    st = StageResult("reconciliation")
    pos = {p["po_number"]: p for p in match.data.get("pos", [])}
    lines = match.data.get("lines", [])
    if not pos:
        st.skipped = True
        st.summary = "Skipped: no PO to reconcile against"
        return st
    rate = match.data.get("tax_rate") or next(iter(pos.values()))["tax_rate_pct"] or 0
    tol = rule("amounts.rupee_tolerance")
    inv_rate = match.data.get("tax_rate")
    if inv_rate is not None:
        for p in pos.values():
            if p.get("tax_rate_pct") is not None and abs(inv_rate - p["tax_rate_pct"]) > 0.01:
                st.add("TAX_RATE_MISMATCH", f"Invoice charges {inv_rate:g}% GST, but {p['po_number']} is at "
                                            f"{p['tax_rate_pct']:g}%", invoice_rate=inv_rate, po_rate=p["tax_rate_pct"])
    if doc.prices_include_tax:
        st.add("TAX_INCLUSIVE_NORMALISED", f"Prices include GST; divided by {1 + rate / 100:g} to compare with the PO")

    # ---- line level
    line_rows = []
    price_issue = None
    for l in lines:
        row = {"line": l["index"] + 1, "description": l["description"], "quantity": l["quantity"],
               "unit_price": l["unit_price_excl"], "amount": l["amount_excl"]}
        m = l["match"]
        if m:
            row.update(po_number=m["po_number"], po_line=m["line_no"], po_qty=m["po_qty"], po_unit_price=m["po_unit_price"])
            if l["unit_price_excl"] is not None and m["po_unit_price"]:
                pct = (l["unit_price_excl"] - m["po_unit_price"]) / m["po_unit_price"] * 100
                row["price_diff_pct"] = round(pct, 2)
                if pct > 0.01:
                    sev = band(pct)
                    f = st.add("PRICE_VARIANCE" if sev != INFO else "WITHIN_TOLERANCE",
                               f"Line {row['line']}: {inr(l['unit_price_excl'])} per unit vs PO price "
                               f"{inr(m['po_unit_price'])} (+{pct:.1f}%)", line=row["line"], pct=round(pct, 2))
                    f.severity = sev if f.code == "PRICE_VARIANCE" else INFO
                    price_issue = f if f.code == "PRICE_VARIANCE" else price_issue
            if l["quantity"] is not None and m["po_qty"] is not None and l["quantity"] > m["po_qty"] + 1e-9:
                st.add("QUANTITY_EXCEEDS_PO", f"Line {row['line']}: {l['quantity']:g} billed vs {m['po_qty']:g} on the PO")
        line_rows.append(row)

    matched = [l for l in lines if l["match"]]
    total_po_lines = sum(len(p["lines"]) for p in pos.values())
    bundled = not matched and len(pos) == 1 and 0 < len(lines) < total_po_lines
    unplanned = [] if bundled else [l for l in lines if not l["match"]]
    if bundled:
        st.add("LINES_BUNDLED", f"{len(lines)} lump-sum line(s) vs {total_po_lines} PO lines: compared at total level")
    for l in unplanned:
        st.add("UNPLANNED_LINE", f"Line {l['index'] + 1} \"{l['description']}\" ({inr(l['amount_excl'])}) is not on the PO",
               line=l["index"] + 1, amount=l["amount_excl"])

    # ---- allocate the invoice total to PO(s)
    if len(pos) == 1 or doc.total is None:
        alloc = {next(iter(pos)): doc.total or 0.0}
    else:
        taxable = {}
        for l in lines:
            if l["match"]:
                taxable[l["match"]["po_number"]] = taxable.get(l["match"]["po_number"], 0) + l["amount_excl"]
        alloc = {po: round(v * (1 + rate / 100), 2) for po, v in taxable.items()}
        if alloc:                                   # put rounding pennies on the largest share
            big = max(alloc, key=alloc.get)
            alloc[big] = round(alloc[big] + (doc.total - sum(alloc.values())), 2) if not unplanned else alloc[big]

    # ---- header level: each PO's share against what that PO still allows
    po_rows, over_findings = [], []
    for po_number, amount in alloc.items():
        p = pos[po_number]
        remaining = p["remaining"]
        over = round(amount - remaining, 2)
        pct = (over / remaining * 100) if remaining > 0 else float("inf")
        po_rows.append({"po_number": po_number, "po_total": p["total"], "already_invoiced": p["consumed"],
                        "remaining_before": remaining, "this_invoice": round(amount, 2),
                        "remaining_after": round(remaining - amount, 2),
                        "over_pct": None if over <= tol else (round(pct, 2) if pct != float("inf") else None)})
        if over <= tol:
            if abs(over) <= tol and not unplanned and not price_issue and not bundled:
                st.add("EXACT_MATCH", f"{inr(amount)} matches what {po_number} allows exactly")
            elif over < -tol:
                st.add("PARTIAL_INVOICE", f"{inr(amount)} of {inr(remaining)} remaining on {po_number}; "
                                          f"{inr(remaining - amount)} stays open")
            continue
        sev = band(pct)
        where = f"{po_number}: {inr(amount)} vs {inr(remaining)} remaining"
        pct_txt = "nothing left on the PO" if pct == float("inf") else f"+{pct:.1f}%"
        if price_issue and not unplanned:
            if _SEV_ORDER[sev] > _SEV_ORDER[price_issue.severity]:
                price_issue.severity = sev                  # the total shows the price issue is bigger
            price_issue.details["header"] = f"{where} ({pct_txt})"
            continue
        if sev == INFO:
            st.add("WITHIN_TOLERANCE", f"{where} ({pct_txt}, within the "
                                       f"{rule('tolerance.approve_up_to_pct'):g}% tolerance)")
        else:
            f = st.add("PO_BALANCE_EXCEEDED", f"{where} ({pct_txt})", pct=None if pct == float("inf") else round(pct, 2))
            f.severity = sev
            over_findings.append(f)

    st.data = {"lines": line_rows, "pos": po_rows, "allocation": {k: round(v, 2) for k, v in alloc.items()},
               "tax_rate": rate}
    problems = [f for f in st.findings if f.severity != INFO]
    st.summary = ("; ".join(f.message for f in problems[:2]) if problems else
                  "; ".join(f.message for f in st.findings if f.code in ("EXACT_MATCH", "PARTIAL_INVOICE",
                                                                          "WITHIN_TOLERANCE"))[:300] or "Reconciled")
    return st


# --------------------------------------------------------------------------------------------- credit notes

def apply_credit_note(doc, vendor_id, store):
    """Find the invoice a credit note reverses and decide what applying it does. Nothing is written here."""
    st = StageResult("credit_note")
    tol = rule("amounts.rupee_tolerance")
    ref = doc.referenced_invoice
    inv = store.find_invoice(vendor_id, ref) if ref else None
    if inv is None:
        st.add("CREDIT_NOTE_UNMATCHED", f"Credit note refers to {ref or 'no invoice'}, which we have no record of")
        st.summary = st.findings[0].message
        return st
    st.data = {"referenced": {k: inv[k] for k in ("invoice_id", "invoice_number", "invoice_date", "total", "status",
                                                  "status_reason", "po_numbers")}}
    if inv["status"] in ("CANCELLED", "REJECTED"):
        st.add("CREDIT_NOTE_UNMATCHED", f"{ref} is already {inv['status'].lower()}; nothing to reverse")
    elif abs((doc.total or 0) - inv["total"]) > tol:
        st.add("CREDIT_NOTE_AMOUNT_MISMATCH", f"Credit {inr(doc.total)} vs invoice {ref} for {inr(inv['total'])}")
    else:
        unpaid = inv["status"] in ("ON_HOLD", "NEEDS_REVIEW")
        st.data["action"] = "cancel_invoice" if unpaid else "restore_po_balance"
        st.add("CREDIT_NOTE_LINKED",
               f"Reverses {ref} ({inr(inv['total'])}) in full; " +
               (f"that invoice was {inv['status'].lower().replace('_', ' ')}"
                + (f" ({inv['status_reason'].split(':')[0]})" if inv['status_reason'] else "")
                + " and will be closed" if unpaid else f"{inr(inv['total'])} goes back to {inv['po_numbers']}"))
    st.summary = st.findings[0].message
    return st
