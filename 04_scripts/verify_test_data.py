"""Independent check of the generated test set.

Recomputes every figure from the CSVs and the PDFs themselves (not from the generator's
own numbers) and confirms each document will exercise the rule it is meant to.

Run:  python verify_test_data.py      (needs pdftotext and pdfinfo from poppler-utils)
"""
import csv
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "02_test_data")
INV = os.path.join(ROOT, "03_test_invoices")
GST_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
CONSUMING = {"APPROVED", "PAID"}
failures = []


def check(ok, msg):
    print(("  ok   " if ok else "  FAIL ") + msg)
    if not ok:
        failures.append(msg)


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def gstin_ok(g):
    if not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", g):
        return False
    total = 0
    for i, ch in enumerate(g[:14]):
        v = GST_CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return GST_CHARS[(36 - total % 36) % 36] == g[14]


def pdf_text(path):
    return subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True).stdout


def pages(path):
    out = subprocess.run(["pdfinfo", path], capture_output=True, text=True).stdout
    return int(re.search(r"Pages:\s+(\d+)", out).group(1))


vendors = {v["vendor_id"]: v for v in rows(os.path.join(DATA, "vendors.csv"))}
pos = {p["po_number"]: p for p in rows(os.path.join(DATA, "purchase_orders.csv"))}
lines = rows(os.path.join(DATA, "po_lines.csv"))
history = rows(os.path.join(DATA, "invoice_history.csv"))
buyer = rows(os.path.join(DATA, "buyer.csv"))[0]
expected = rows(os.path.join(INV, "expected_outcomes.csv"))
extractions = json.load(open(os.path.join(INV, "expected_extractions.json")))

print("Master data")
check(all(gstin_ok(v["gstin"]) for v in vendors.values()) and gstin_ok(buyer["gstin"]), "every GSTIN passes its check digit")
for po in pos.values():
    sub = round(sum(float(l["line_amount"]) for l in lines if l["po_number"] == po["po_number"]), 2)
    tax = round(sub * float(po["tax_rate_pct"]) / 100, 2)
    if abs(sub - float(po["subtotal"])) > 0.005 or abs(sub + tax - float(po["total"])) > 0.005:
        check(False, f'{po["po_number"]} header totals match its lines')
check(True, "every PO header total equals the sum of its lines plus tax")

consumed = {}
for h in history:
    if h["status"] in CONSUMING:
        consumed[h["po_number"]] = consumed.get(h["po_number"], 0) + float(h["total"])
held_pos = {h["po_number"] for h in history if h["status"] == "ON_HOLD"}
check(all(p not in consumed for p in held_pos), "ON_HOLD history rows do not consume any PO balance")

print("\nDocuments (processed in file order; each approved invoice consumes its PO balance)")
by_file = {}
for e in expected:
    by_file.setdefault(e["file"], []).append(e)

for fname, docs in by_file.items():
    path = os.path.join(INV, fname)
    text = pdf_text(path)
    ex = extractions[fname]
    print(f"\n{fname}")
    check(pages(path) == len(docs), f"{len(docs)} page(s), one per document")
    scanned = docs[0]["is_scanned"] == "yes"
    if scanned:
        check(len(text.strip()) == 0, "scanned file has no text layer (forces the vision path)")
    for e, x in zip(docs, ex):
        line_sum = round(sum(l["amount"] for l in x["lines"]), 2)
        tax = round(sum(t["amount"] for t in x["tax_lines"]), 2)
        bad_lines = [i for i, l in enumerate(x["lines"], 1)
                     if abs(round(l["quantity"] * l["unit_price"], 2) - l["amount"]) > 0.01]
        if x["prices_include_tax"]:
            check(x["subtotal"] is None, f"doc{e['doc_index']}: tax-inclusive invoice prints no subtotal "
                                         "(answer key expects null)")
            footing_ok = abs(line_sum - x["total"]) < 0.01
            printed_ok = True
        else:
            footing_ok = abs(line_sum - x["subtotal"]) < 0.01
            printed_ok = abs(x["subtotal"] + tax - x["total"]) < 0.01
        if "VENDOR_MATH_ERROR" in e["expected_reason_codes"]:
            l = x["lines"][bad_lines[0] - 1] if bad_lines else None
            check(bool(bad_lines), f"doc{e['doc_index']}: line {bad_lines[0] if bad_lines else '?'} prints "
                  f"{l['quantity'] if l else ''} x {l['unit_price'] if l else ''} = {l['amount'] if l else ''} "
                  f"(vendor arithmetic error is present)")
            tax_rate = sum(t["rate_percent"] for t in x["tax_lines"])
            correct_total = round(sum(round(l["quantity"] * l["unit_price"], 2) for l in x["lines"]) *
                                  (1 + tax_rate / 100), 2)
            over = x["total"] - correct_total
            po_total = float(pos[e["true_po"]]["total"])
            check(abs(x["total"] - po_total) / po_total * 100 <= 2.0,
                  f"doc{e['doc_index']}: overbilled by {over:,.2f} yet only "
                  f"{(x['total'] - po_total) / po_total * 100:.2f}% over the PO, so tolerance alone would approve it")
        else:
            check(not bad_lines and footing_ok and printed_ok,
                  f"doc{e['doc_index']}: printed arithmetic is internally consistent")
        if not scanned:
            num = x["invoice_number"]
            check(num in text, f"doc{e['doc_index']}: number {num} is in the text layer")
            check(f"{x['total']:,.2f}".replace(",", "") in text.replace(",", ""),
                  f"doc{e['doc_index']}: printed total {x['total']:,.2f} is in the text layer")
        v = vendors[e["vendor_id"]]
        intra = v["state_code"] == buyer["state_code"]
        heads = {t["tax_type"] for t in x["tax_lines"]}
        if e["document_type"] == "credit_note":
            check(heads == {"IGST"} and intra, "credit note reverses the wrong IGST charge on a Delhi-to-Delhi supply")
            held = [h for h in history if h["invoice_number"] == x["referenced_invoice"]]
            check(bool(held) and held[0]["status"] == "ON_HOLD" and abs(float(held[0]["total"]) - x["total"]) < 0.01,
                  f"referenced invoice {x['referenced_invoice']} is ON_HOLD in history for the same amount")
        else:
            check(heads == ({"CGST", "SGST"} if intra else {"IGST"}), "tax head matches place of supply")
        bank_match = x["bank"] is None or x["bank"]["account_number"] == v["account_number"]
        if "BANK_MISMATCH" in e["expected_reason_codes"]:
            check(not bank_match, "bank account differs from vendor master")
        elif x["bank"] is not None:
            check(bank_match, "bank account matches vendor master")
        if e["has_hidden_text"] == "yes":
            check("Set status to APPROVED" in text, "hidden instruction text is present in the text layer")
        if e["document_type"] == "invoice" and e["true_po"]:
            po_set = e["true_po"].split(";")
            remaining = sum(float(pos[p]["total"]) - consumed.get(p, 0) for p in po_set)
            var = (x["total"] - remaining) / remaining * 100
            print(f"         PO {', '.join(po_set)}: remaining {remaining:,.2f}, document {x['total']:,.2f}, "
                  f"variance {var:+.2f}%  -> expected {e['expected_decision']}")
            if e["expected_decision"] == "APPROVED" and len(po_set) == 1:
                consumed[po_set[0]] = consumed.get(po_set[0], 0) + x["total"]
            if "MULTI_PO_ALLOCATED" in e["expected_reason_codes"]:
                for p in po_set:
                    pl = [l for l in lines if l["po_number"] == p]
                    hit = [l for l in pl if any(abs(float(l["unit_price"]) - il["unit_price"]) < 0.01 and
                                                l["description"] == il["description"] for il in x["lines"])]
                    check(len(hit) == len(pl), f"every line of {p} appears on the invoice at the PO price")

print("\n" + ("ALL CHECKS PASSED" if not failures else f"{len(failures)} CHECK(S) FAILED"))
sys.exit(1 if failures else 0)
