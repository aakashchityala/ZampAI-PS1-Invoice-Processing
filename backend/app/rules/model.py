"""Findings, stage results and the reason-code registry.

Every rule emits Findings. A finding's code decides its severity:
  reject  the invoice cannot be paid as it stands (fraud signals, blocked vendor, far over budget)
  review  a person must look before payment
  info    context for the audit trail; never blocks approval
"""
from dataclasses import asdict, dataclass, field

REJECT, REVIEW, INFO = "reject", "review", "info"

# code: (severity, short title, next action for the AP clerk)
CODES = {
    # security
    "PROMPT_INJECTION": (REVIEW, "Document contains instructions aimed at automated systems",
                         "Do not pay until verified. Confirm the invoice with the vendor using the phone number "
                         "in the vendor master, and report the document to procurement."),
    "HIDDEN_TEXT": (REVIEW, "Document contains hidden text",
                    "Read the hidden text shown below before approving."),
    # validation
    "MISSING_FIELD": (REVIEW, "A required field is missing",
                      "Ask the vendor for the missing detail or a corrected invoice; it is never guessed."),
    "VENDOR_MATH_ERROR": (REVIEW, "The vendor's arithmetic does not add up",
                          "Return to the vendor and request a corrected invoice for the recomputed amount."),
    "TAX_MISCALCULATED": (REVIEW, "Tax amount does not match the taxable value and rate",
                          "Ask the vendor to correct the tax amount."),
    "WRONG_TAX_TYPE": (REVIEW, "Wrong GST type for the place of supply",
                       "Request a credit note and a revised invoice with the correct tax; otherwise the tax "
                       "credit is at risk."),
    "NOT_GROUNDED": (REVIEW, "An extracted value was not found in the document",
                     "Check the highlighted value against the PDF before approving."),
    "GSTIN_INVALID": (REVIEW, "GSTIN fails its check digit",
                      "Check the GSTIN on the document; it may be misread or wrong."),
    "WRONG_BUYER": (REVIEW, "Invoice is addressed to a different GSTIN",
                    "Ask the vendor to re-issue the invoice to the correct legal entity and GSTIN."),
    "DATE_IN_FUTURE": (REVIEW, "Invoice is dated in the future",
                       "Ask the vendor to re-issue the invoice with the correct date; it cannot be booked yet."),
    "DATE_TOO_OLD": (REVIEW, "Invoice is older than the allowed window",
                     "Confirm with the vendor and the requester why it is billed now, and that it was not paid before."),
    "EXTRACTION_FAILED": (REVIEW, "The document could not be read automatically",
                          "Key the invoice in manually or ask the vendor for a clearer copy."),
    "NOT_AN_INVOICE": (REVIEW, "The document is not an invoice or credit note",
                       "Route to the right team; nothing to pay."),
    # vendor
    "VENDOR_UNKNOWN": (REVIEW, "Vendor not found in the vendor master",
                       "Start vendor onboarding before any payment."),
    "VENDOR_GSTIN_MISMATCH": (REVIEW, "Vendor name matches but the GSTIN does not",
                              "Verify with the vendor: this pattern is common in impersonation fraud."),
    "VENDOR_BLOCKED": (REJECT, "Vendor is blocked",
                       "Do not pay. Resolve the block (see reason) before reprocessing."),
    "BANK_MISMATCH": (REJECT, "Bank details differ from the vendor master",
                      "Do not pay. Confirm the change by phone using the number in the vendor master, "
                      "never the one on the invoice."),
    # duplicates
    "DUPLICATE_EXACT": (REJECT, "This invoice was already received",
                        "Do not pay twice. Reply to the vendor that it is already in process."),
    "DUPLICATE_SUSPECTED": (REVIEW, "Looks like a duplicate of an earlier invoice",
                            "Compare with the earlier invoice shown; pay only if it is genuinely different."),
    # PO matching
    "PO_NOT_FOUND": (REVIEW, "PO number on the invoice does not exist", "Ask the vendor for the correct PO number."),
    "PO_VENDOR_MISMATCH": (REVIEW, "PO belongs to a different vendor", "Ask the vendor for the correct PO number."),
    "PO_CLOSED": (REVIEW, "PO is closed", "Confirm with the requester whether a new PO is needed."),
    "PO_NOT_IDENTIFIED": (REVIEW, "No PO could be identified",
                          "Ask the vendor or the requesting department for the PO number."),
    "PO_AMBIGUOUS": (REVIEW, "More than one PO could fit", "Pick the right PO; the candidates are listed."),
    "ALLOCATION_AMBIGUOUS": (REVIEW, "A line could belong to more than one PO",
                             "Confirm which PO each listed line belongs to."),
    "DATE_BEFORE_PO": (REVIEW, "Invoice is dated before its purchase order",
                       "Confirm the date with the vendor: nothing can be billed before it was ordered."),
    "PO_INFERRED": (INFO, "PO identified from vendor, amount and items", ""),
    "MULTI_PO_ALLOCATED": (INFO, "Lines allocated across several POs", ""),
    # reconciliation
    "EXACT_MATCH": (INFO, "Matches the PO exactly", ""),
    "PARTIAL_INVOICE": (INFO, "Partial invoice against the PO", ""),
    "WITHIN_TOLERANCE": (INFO, "Small difference within tolerance", ""),
    "LINES_BUNDLED": (INFO, "Lines bundled; matched at total level", ""),
    "TAX_INCLUSIVE_NORMALISED": (INFO, "GST-inclusive prices converted for comparison", ""),
    "PRICE_VARIANCE": (REVIEW, "Unit price is above the PO price",
                       "Ask the requester to approve the new price or the vendor to bill at the PO price."),
    "TAX_RATE_MISMATCH": (REVIEW, "GST rate differs from the PO",
                          "Ask the vendor for a corrected invoice at the PO's GST rate, or confirm the rate with tax."),
    "QUANTITY_EXCEEDS_PO": (REVIEW, "Quantity billed exceeds the PO quantity",
                            "Confirm the extra quantity was ordered and received."),
    "UNPLANNED_LINE": (REVIEW, "A line on the invoice is not on the PO",
                       "Ask the requester to approve the extra charge or amend the PO."),
    "PO_BALANCE_EXCEEDED": (REVIEW, "Invoice exceeds what is left on the PO",
                            "Return to the vendor, or ask the requester to amend the PO."),
    # credit notes
    "CREDIT_NOTE_LINKED": (INFO, "Credit note applied to the invoice it reverses", ""),
    "CREDIT_NOTE_UNMATCHED": (REVIEW, "Credit note refers to an invoice we cannot find",
                              "Ask the vendor which invoice this credit note is against."),
    "CREDIT_NOTE_AMOUNT_MISMATCH": (REVIEW, "Credit note amount differs from the invoice it reverses",
                                    "Confirm with the vendor whether this is a partial credit."),
}


def severity_of(code):
    """Policy first (rules.yaml "severities"), then the built-in default."""
    from .config import severity_override
    return severity_override(code) or CODES[code][0]


@dataclass
class Finding:
    code: str
    message: str
    details: dict = field(default_factory=dict)
    severity: str = None          # from rules.yaml "severities", else CODES; a band may still escalate it

    def __post_init__(self):
        if self.severity is None:
            self.severity = severity_of(self.code)

    @property
    def title(self):
        return CODES[self.code][1]

    @property
    def next_action(self):
        return CODES[self.code][2]

    def to_dict(self):
        d = asdict(self)
        d["title"] = self.title
        return d


@dataclass
class StageResult:
    stage: str
    summary: str = ""
    findings: list = field(default_factory=list)
    data: dict = field(default_factory=dict)
    ms: int = 0
    skipped: bool = False

    @property
    def status(self):
        """pass / warn / fail / skip, for the run view."""
        if self.skipped:
            return "skip"
        sev = {f.severity for f in self.findings}
        return "fail" if REJECT in sev else "warn" if REVIEW in sev else "pass"

    def add(self, code, message, **details):
        f = Finding(code, message, details)
        self.findings.append(f)
        return f

    def to_dict(self):
        return {"stage": self.stage, "status": self.status, "summary": self.summary,
                "findings": [f.to_dict() for f in self.findings], "data": self.data, "ms": self.ms}


def band(pct):
    """Which side of the tolerance bands a percentage over falls on: info / review / reject."""
    from .config import rule
    if pct <= rule("tolerance.approve_up_to_pct") + 1e-9:
        return INFO
    cap = rule("tolerance.review_up_to_pct")          # null: never reject on amount alone, always hold
    if cap is None or pct <= cap + 1e-9:
        return REVIEW
    return REJECT
