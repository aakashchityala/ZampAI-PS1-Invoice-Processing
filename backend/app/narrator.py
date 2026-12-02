"""Second AI step: write the explanation, next action and vendor email from the decision facts.

The model never decides and never sees the PDF. It gets only facts the rules engine produced, so
hidden text in an invoice cannot reach it. What it writes is checked before use:
  - every number in it must appear in the facts (no invented amounts, dates or percentages)
  - the first sentence must state the decision the code made, and nothing may contradict it
If a check fails, or the model is unavailable, the template text is used. The run view shows which.
"""
import hashlib
import json
import re

from .extraction import cache
from .extraction.extractor import parse_json
from .extraction.providers import ProviderError, make_provider
from .rules.checks import inr

NARRATOR_VERSION = "2026-12-01.1"

# Findings the vendor can fix or must answer. Security, bank and internal findings are not emailed.
VENDOR_FACING = {"VENDOR_MATH_ERROR", "TAX_MISCALCULATED", "WRONG_TAX_TYPE", "MISSING_FIELD", "WRONG_BUYER",
                 "PRICE_VARIANCE", "QUANTITY_EXCEEDS_PO", "UNPLANNED_LINE", "PO_BALANCE_EXCEEDED", "PO_NOT_FOUND",
                 "PO_NOT_IDENTIFIED", "PO_CLOSED", "DUPLICATE_EXACT", "DUPLICATE_SUSPECTED", "VENDOR_BLOCKED",
                 "CREDIT_NOTE_UNMATCHED", "CREDIT_NOTE_AMOUNT_MISMATCH", "DATE_IN_FUTURE", "DATE_TOO_OLD",
                 "DATE_BEFORE_PO", "TAX_RATE_MISMATCH"}
NOT_TO_VENDOR = {"PROMPT_INJECTION", "HIDDEN_TEXT", "BANK_MISMATCH", "VENDOR_GSTIN_MISMATCH", "NOT_GROUNDED"}

# What the email asks the vendor to do, per finding.
ASKS = {"VENDOR_MATH_ERROR": "Please send a corrected invoice with the line amount fixed.",
        "TAX_MISCALCULATED": "Please send a corrected invoice with the tax recalculated.",
        "WRONG_TAX_TYPE": "Please send a corrected invoice with the right tax type for this supply.",
        "MISSING_FIELD": "Please send a complete invoice with the missing details.",
        "WRONG_BUYER": "Please reissue the invoice to the correct billing entity.",
        "PRICE_VARIANCE": "Please bill at the purchase order price, or tell us if a price change was agreed and "
                          "with whom.",
        "QUANTITY_EXCEEDS_PO": "Please bill only the ordered quantity, or share the approval for the extra quantity.",
        "UNPLANNED_LINE": "Please share the approval for charges not on the purchase order, or remove them.",
        "PO_BALANCE_EXCEEDED": "Please send a revised invoice within the purchase order amount, or share the approval "
                               "for the excess.",
        "PO_NOT_FOUND": "Please confirm the correct purchase order number.",
        "PO_NOT_IDENTIFIED": "Please confirm the purchase order this invoice is for.",
        "PO_CLOSED": "Please confirm the purchase order this invoice is for; the one quoted is closed.",
        "DUPLICATE_EXACT": "This looks like an invoice we already have. Please confirm whether it is a duplicate.",
        "DUPLICATE_SUSPECTED": "Please confirm whether this is a new invoice or a copy of the earlier one.",
        "VENDOR_BLOCKED": "Please send your renewed KYC documents so we can reactivate your account with us.",
        "CREDIT_NOTE_UNMATCHED": "Please tell us which invoice this credit note is for.",
        "CREDIT_NOTE_AMOUNT_MISMATCH": "Please confirm the credit amount, or send a revised credit note.",
        "DATE_IN_FUTURE": "Please re-issue the invoice with the correct invoice date.",
        "DATE_TOO_OLD": "Please confirm the invoice date and why it is being billed now.",
        "DATE_BEFORE_PO": "Please confirm the invoice date; it is earlier than our purchase order.",
        "TAX_RATE_MISMATCH": "Please send a corrected invoice at the GST rate on our purchase order, or confirm "
                             "the rate that applies.",
        "_": "Please reply with an explanation or a corrected document."}

STATUS_WORDS = {"APPROVED": ("approv",), "NEEDS_REVIEW": ("review", "hold", "held"),
                "REJECTED": ("reject",), "CREDIT_APPLIED": ("credit",)}
CONTRADICTIONS = {"NEEDS_REVIEW": ("is approved", "has been approved", "approved for payment", "is rejected"),
                  "REJECTED": ("is approved", "has been approved", "approved for payment"),
                  "APPROVED": ("is rejected", "on hold", "needs review")}

SYSTEM = """You write short, plain-English notes for an accounts payable team about an invoice decision that
has ALREADY been made by a rules engine. You never change or question the decision.
Rules:
1. Use only the facts given. Do not add any number, date, amount or percentage that is not in the facts.
   Write money exactly as given (Indian format with the rupee sign).
2. explanation: 2 to 4 sentences. The first sentence states the decision in plain words ("approved",
   "on hold for review", "rejected", "applied as a credit"). Never write internal codes such as NEEDS_REVIEW
   or VENDOR_UNKNOWN; describe the problem instead. Then the reasons, most serious
   first, with the specific figures. No headings, no bullet points.
3. next_action: one sentence telling the AP clerk what to do now, as a direct instruction ("Hold the invoice
   and ...", "Release it for payment."). Never mention the input fields or flags you were given (for example
   whether a vendor email is needed); just say what to do.
4. vendor_email: only if needs_vendor_email is true; otherwise leave subject and body empty. A polite, specific
   email from the AP team to the vendor asking for what is needed (a corrected invoice, a credit note, an
   explanation). Mention only the vendor_issues, and ask for exactly what what_to_ask_vendor says. Never mention
   security checks, hidden text, bank details or internal holds. Sign off as "Accounts Payable, <buyer name>". No placeholders in square brackets.
Reply with JSON only."""

SCHEMA = {"title": "Narration", "type": "object", "additionalProperties": False,
          "required": ["explanation", "next_action", "vendor_email"],
          "properties": {"explanation": {"type": "string"}, "next_action": {"type": "string"},
                         "vendor_email": {"type": "object", "additionalProperties": False,
                                          "required": ["subject", "body"],
                                          "properties": {"subject": {"type": "string"}, "body": {"type": "string"}}}}}

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _norm(n):
    try:
        v = float(n.replace(",", ""))
    except ValueError:
        return n
    return str(int(v)) if v == int(v) else f"{v:.2f}".rstrip("0").rstrip(".")


def numbers(text):
    return {_norm(m) for m in _NUM.findall(text or "")}


def _safe_message(f):
    """Security findings quote the hidden text; the writer gets a neutral description instead."""
    if f.code in ("PROMPT_INJECTION", "HIDDEN_TEXT"):
        return ("The PDF contains text hidden from human readers"
                + (" that addresses automated systems; the invoice is on security hold" if f.code == "PROMPT_INJECTION"
                   else "") + ". The hidden text was not used for any decision.")
    return f.message


def derived(nums):
    """Facts plus the difference or sum of any two amounts in them (e.g. "over by Rs 5,664")."""
    vals = sorted({float(n) for n in nums if re.fullmatch(r"\d+(\.\d+)?", n) and float(n) >= 100})
    out = set(nums)
    for i, a in enumerate(vals):
        for b in vals[i + 1:]:
            out.add(_norm(f"{b - a:.2f}"))
            out.add(_norm(f"{a + b:.2f}"))
    return out


INTERNAL = re.compile(r"hidden text|hidden content|security (check|scan|hold|review|flag)|prompt|injection|"
                      r"automated (system|processing)|bank (detail|account|change)|account (number|no\b)|ifsc|"
                      r"internal (check|control|review)|fraud", re.I)

# The writer echoing its own inputs back ("since no vendor email is required ...").
LEAKED_INPUT = re.compile(r"needs_vendor_email|vendor_issues|what_to_ask_vendor|template_|"
                          r"(no|a) vendor email is (not )?(required|needed)|"
                          r"(vendor )?email (is|was) (not )?(required|needed)", re.I)


def _without_names(text, facts):
    """Vendor and buyer names and the AP sign-off are allowed (e.g. "Indus Security Services")."""
    for name in (facts.get("vendor"), facts.get("buyer"), "Accounts Payable"):
        if name:
            text = re.sub(re.escape(name), " ", text, flags=re.I)
    return text


def build_facts(status, doc, findings, vendor, buyer, template):
    """Everything the writer may use. Nothing from the PDF beyond what the rules engine accepted."""
    vendor_issues = [f for f in findings if f.code in VENDOR_FACING]
    asks = list(dict.fromkeys(ASKS.get(f.code, ASKS["_"]) for f in vendor_issues))
    template_text = template["explanation"]
    for f in findings:
        if f.code in ("PROMPT_INJECTION", "HIDDEN_TEXT"):
            pieces = [f.details.get("hidden_text") or ""] + list(f.details.get("phrases") or [])
            template_text = re.sub(r'\s*[^.:]*hides text[^"]*"[^"]*"\.?', " " + _safe_message(f), template_text)
            if any(len(p) > 12 and p in template_text for p in pieces):     # belt and braces
                template_text = template_text.split(":", 1)[0] + ": " + _safe_message(f)
    return {
        "decision": status,
        "document_type": doc.document_type,
        "vendor": (vendor or {}).get("legal_name") or doc.vendor_name,
        "vendor_email": (vendor or {}).get("remit_email") or "",
        "buyer": (buyer or {}).get("name", ""),
        "invoice_number": doc.invoice_number,
        "invoice_date": doc.invoice_date,
        "total": inr(doc.total),
        "po_references": doc.po_references,
        "findings": [{"code": f.code, "title": f.title, "severity": f.severity, "message": _safe_message(f)}
                     for f in findings],
        "vendor_issues": [f.message for f in vendor_issues],
        "what_to_ask_vendor": asks,
        # Only to an address from the vendor master: an unknown vendor gets no email until onboarded.
        "needs_vendor_email": bool(vendor_issues) and status in ("NEEDS_REVIEW", "REJECTED")
                              and bool((vendor or {}).get("remit_email")),
        "template_explanation": template_text,
        "template_next_action": template["next_action"],
    }


def check(text_out, facts):
    """Reasons the AI text cannot be used (empty list = fine)."""
    problems = []
    allowed = derived(numbers(json.dumps(facts, ensure_ascii=False))) | {str(i) for i in range(0, 11)}
    body = " ".join([text_out["explanation"], text_out["next_action"], text_out["vendor_email"]["subject"],
                     text_out["vendor_email"]["body"]])
    extra = sorted(numbers(body) - allowed)
    if extra:
        problems.append(f"numbers not in the facts: {', '.join(extra[:5])}")
    first = re.split(r"(?<=[.!?])\s", text_out["explanation"].strip(), maxsplit=1)[0].lower()
    if not any(w in first for w in STATUS_WORDS[facts["decision"]]):
        problems.append("first sentence does not state the decision")
    low = text_out["explanation"].lower()
    for phrase in CONTRADICTIONS.get(facts["decision"], ()):
        if phrase in low:
            problems.append(f"contradicts the decision (\"{phrase}\")")
    if re.search(r"\b[A-Z]+(?:_[A-Z]+)+\b", text_out["explanation"] + " " + text_out["vendor_email"]["body"]):
        problems.append("internal code in the text")
    if LEAKED_INPUT.search(text_out["explanation"] + " " + text_out["next_action"]):
        problems.append("text repeats an input field instead of plain wording")
    if not text_out["explanation"].strip() or not text_out["next_action"].strip():
        problems.append("empty explanation or next action")
    email = text_out["vendor_email"]
    if facts["needs_vendor_email"] and not (email["subject"].strip() and email["body"].strip()):
        problems.append("vendor email missing")
    if re.search(r"\[[^\]]+\]", email["body"] + email["subject"]):
        problems.append("email has a [placeholder]")
    if email["body"] and INTERNAL.search(_without_names(email["subject"] + " " + email["body"], facts)):
        problems.append("email mentions an internal check")
    return problems


def template_email(facts):
    if not facts["needs_vendor_email"]:
        return {"subject": "", "body": ""}
    issues = "\n".join(f"- {m}" for m in facts["vendor_issues"])
    asks = " ".join(facts.get("what_to_ask_vendor") or [ASKS["_"]])
    return {"subject": f"Invoice {facts['invoice_number']}: clarification needed",
            "body": (f"Dear {facts['vendor']} team,\n\nWe have received invoice {facts['invoice_number']} dated "
                     f"{facts['invoice_date']} for {facts['total']}. Before we can process it, please look at the "
                     f"following:\n\n{issues}\n\n{asks}\n\nRegards,\nAccounts Payable, {facts['buyer']}")}


def narrate(facts, provider=None, settings=None, use_cache=True):
    """Returns dict(explanation, next_action, vendor_email, source, note, model, usage)."""
    fallback = {"explanation": facts["template_explanation"], "next_action": facts["template_next_action"],
                "vendor_email": template_email(facts), "source": "template", "note": "", "model": None,
                "usage": None}
    if settings is None or not settings.ai_explanations:
        return fallback | {"note": "AI explanations are off"}
    if provider is None:
        try:
            provider = make_provider(settings)
        except Exception as e:                                         # noqa: BLE001
            return fallback | {"note": f"no AI provider: {e}"}
    if provider.name == "replay":
        return fallback | {"note": "offline replay mode"}
    if provider.name == "sample":
        return fallback | {"note": "sample invoice"}
    model = settings.narrator_model if provider.name == "anthropic" else provider.models[0]

    key = hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()[:24] + f"-{model}-{NARRATOR_VERSION}"
    cdir = settings.cache_dir.parent / "narrations"
    if use_cache and (hit := cache.load(cdir, key)):
        return hit | {"source": "ai", "note": "from cache"}

    prompt = "Facts:\n" + json.dumps(facts, ensure_ascii=False, indent=1) + "\n\nWrite the JSON now."
    try:
        raw = provider.call(SYSTEM, prompt, [], SCHEMA, model)
        out = parse_json(raw.text)
        out = {"explanation": str(out.get("explanation", "")), "next_action": str(out.get("next_action", "")),
               "vendor_email": {"subject": str((out.get("vendor_email") or {}).get("subject", "")),
                                "body": str((out.get("vendor_email") or {}).get("body", ""))}}
    except Exception as e:                                             # noqa: BLE001 - any failure: template
        return fallback | {"note": f"AI writer unavailable ({str(e)[:80]}); template used"}
    if not facts["needs_vendor_email"]:
        out["vendor_email"] = {"subject": "", "body": ""}
    problems = check(out, facts)
    if problems:
        return fallback | {"note": "AI text rejected: " + "; ".join(problems) + "; template used", "model": model}
    result = out | {"source": "ai", "note": "", "model": raw.model, "usage": raw.usage}
    cache.save(cdir, key, result)
    return result
