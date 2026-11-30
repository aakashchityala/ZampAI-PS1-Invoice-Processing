"""Turn findings into one decision, reason codes, a plain-English explanation and a next action.

The decision is pure code: the worst severity among all findings wins. The explanation is a
template filled from the findings, so it is always available, even with no model connection.
"""
from datetime import date, timedelta

from .checks import inr
from .model import INFO, REJECT, REVIEW

APPROVED, NEEDS_REVIEW, REJECTED, CREDIT_APPLIED = "APPROVED", "NEEDS_REVIEW", "REJECTED", "CREDIT_APPLIED"
_RANK = {REJECT: 0, REVIEW: 1, INFO: 2}


def decide(document_type, findings):
    sev = {f.severity for f in findings}
    if REJECT in sev:
        status = REJECTED
    elif REVIEW in sev:
        status = NEEDS_REVIEW
    else:
        status = CREDIT_APPLIED if document_type == "credit_note" else APPROVED
    ordered = sorted(findings, key=lambda f: _RANK[f.severity])
    codes = []
    for f in ordered:
        if f.code not in codes:
            codes.append(f.code)
    return status, codes, ordered


def explain(status, doc, findings, vendor=None, recon=None):
    """(headline, explanation, next_action) for the run view."""
    vname = (vendor or {}).get("legal_name") or doc.vendor_name or "Vendor"
    num = doc.invoice_number or "(no number)"
    problems = [f for f in findings if f.severity != INFO]

    if status == CREDIT_APPLIED:
        link = next((f for f in findings if f.code == "CREDIT_NOTE_LINKED"), None)
        return ("Credit note applied",
                f"Credit note {num} from {vname} for {inr(doc.total)}: {link.message if link else ''}. Nothing to pay.",
                "None. The reversed invoice is closed automatically.")

    if status == APPROVED:
        parts = []
        for f in findings:
            if f.code in ("EXACT_MATCH", "PARTIAL_INVOICE", "WITHIN_TOLERANCE", "MULTI_PO_ALLOCATED", "PO_INFERRED",
                          "LINES_BUNDLED", "TAX_INCLUSIVE_NORMALISED"):
                parts.append(f.message.rstrip("."))
        due = ""
        if doc.invoice_date and vendor and vendor.get("payment_terms_days"):
            d = date.fromisoformat(doc.invoice_date) + timedelta(days=int(vendor["payment_terms_days"]))
            due = f" Payment due {d.strftime('%d %b %Y')} ({vendor['payment_terms_days']}-day terms)."
        return ("Approved",
                f"{vname} invoice {num} for {inr(doc.total)} is approved. " + ". ".join(parts) + "." + due,
                "Schedule payment.")

    head = "Rejected" if status == REJECTED else "Hold for review"
    reasons = " ".join(f"{f.message.rstrip('.')}." for f in problems[:3])
    more = f" ({len(problems) - 3} more issue(s) in the stages below.)" if len(problems) > 3 else ""
    action = problems[0].next_action if problems else ""
    if any(f.code == "PROMPT_INJECTION" for f in problems):
        action = next(f for f in problems if f.code == "PROMPT_INJECTION").next_action + " " + (
            next((f.next_action for f in problems if f.code != "PROMPT_INJECTION"), ""))
        reasons = reasons.replace("Found hidden text", "The PDF hides text")
    return head, f"{vname} invoice {num} for {inr(doc.total)}: {reasons}{more}", action.strip()
