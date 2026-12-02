"""process_file(): one PDF in, a decision per document out, with a full stage-by-stage trace.

    intake -> security -> extraction (AI)           once per file
    for each document in the file, in order:
      validation -> vendor -> duplicates -> (credit_note | po_match -> reconciliation) -> decision
      ... and the result is saved before the next document starts, so a credit note on page 1
      already counts when the revised invoice on page 2 is checked.

Every stage reports to on_event as it finishes, which is what the live run view streams.
"""
import json
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .config import get_settings
from .db import Store
from .extraction.extractor import extract
from .extraction.pdf_reader import read_pdf
from .narrator import build_facts, narrate
from .rules.checks import check_duplicates, check_vendor, inr, validate
from .rules.decision import APPROVED, CREDIT_APPLIED, NEEDS_REVIEW, REJECTED, decide, explain
from .rules.matching import apply_credit_note, match_po, reconcile
from .rules.model import StageResult
from .rules.security import scan_pdf

# Progress and error text from extraction names the model ("claude-sonnet-5-5: calling (text path)").
# The screens only ever say "AI", so model ids are replaced before anything is shown or saved.
_MODEL_ID = re.compile(r"\b(?:claude|gemini|gpt)[\w.\-]*", re.I)
_PLAIN = [(re.compile(r"^AI: calling \((\w+) path\)$"), "Reading the invoice with AI"),
          (re.compile(r"^AI: ok$"), "AI reply received"), (re.compile(r"^cache hit$"), "Read earlier; using the saved result")]


def plain(text):
    text = _MODEL_ID.sub("AI", text or "")
    timer, rest = re.match(r"(\s*\d+(?:\.\d+)?s\s+)?(.*)$", text, re.S).groups()   # "  3.5s  AI: ok"
    for pat, rep in _PLAIN:
        if pat.match(rest):
            return (timer or "") + rep
    return text

STATUS_FOR_DECISION = {APPROVED: "APPROVED", NEEDS_REVIEW: "NEEDS_REVIEW", REJECTED: "REJECTED",
                       CREDIT_APPLIED: "CREDIT_APPLIED"}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _timed(fn, *a, **k):
    t = time.monotonic()
    st = fn(*a, **k)
    st.ms = int((time.monotonic() - t) * 1000)
    return st


def process_file(path, store=None, provider=None, settings=None, use_cache=True, source_name=None, on_event=None,
                 file_name=None, run_id=None):
    store = store or Store()
    settings = settings or get_settings()
    path = Path(path)
    emit = on_event or (lambda e: None)
    t0 = time.monotonic()
    pdf = read_pdf(path)

    prior = store.run_by_sha(pdf.sha256)
    if prior:                                   # idempotency: same file never processed (or paid) twice
        run = json.loads(prior["result_json"])
        run["replayed"] = True
        run["requested_run_id"] = run_id
        emit({"type": "replayed", "run_id": run["run_id"], "message": "This exact file was already processed; "
                                                                      "showing the earlier result"})
        return run

    run = {"run_id": run_id or uuid.uuid4().hex[:10], "file_name": file_name or path.name, "sha256": pdf.sha256,
           "started_at": _now(), "status": "running", "source_name": source_name, "mode": pdf.mode, "file_stages": [], "documents": []}
    emit({"type": "run_started", "run_id": run["run_id"], "file_name": run["file_name"], "mode": pdf.mode})

    def file_stage(st):
        d = st.to_dict()
        run["file_stages"].append(d)
        emit({"type": "stage", "doc_index": 0, **d})

    # ---- intake
    intake = StageResult("intake", data={"pages": len(pdf.pages), "path": pdf.mode, "sha256": pdf.sha256[:16]})
    intake.summary = (f"{len(pdf.pages)} page(s); " + ("text layer found, reading as text" if pdf.mode == "text"
                                                       else "no text layer (scanned), reading as image"))
    file_stage(intake)

    # ---- security (before the model sees anything)
    security = _timed(scan_pdf, path)
    file_stage(security)

    # ---- extraction (the only AI step in the decision path)
    emit({"type": "stage_started", "doc_index": 0, "stage": "extraction"})
    t = time.monotonic()
    outcome = extract(path, provider=provider, settings=settings, use_cache=use_cache,
                      source_name=source_name, on_event=lambda m: emit({"type": "log", "message": plain(m)}))
    ex = StageResult("extraction", ms=int((time.monotonic() - t) * 1000))
    run.update(provider=outcome.provider, model=outcome.model)
    if not outcome.ok:
        ex.add("EXTRACTION_FAILED", f"Could not read the document: {plain(outcome.error)}")
        ex.summary = "Extraction failed; sent to a person"
        file_stage(ex)
        _finish_failed(run, store, ex, emit, t0)
        return run
    docs = outcome.result.documents
    ex.data = {"documents": [d.model_dump() for d in docs], "cached": outcome.cached, "usage": outcome.usage,
               "events": [plain(e) for e in outcome.events]}
    how = {"replay": " from the answer key (offline mode, no AI call)",
           "sample": " from the sample data (no AI call)"}.get(outcome.provider)
    ex.summary = (f"{len(docs)} document(s) read via {pdf.mode} path" + (" (from cache)" if outcome.cached else
                  how or f" by AI in {outcome.seconds:.1f}s"))
    file_stage(ex)

    page_text = "\n".join(p.text for p in pdf.pages) if pdf.mode == "text" else None
    buyer = store.buyer()
    for i, doc in enumerate(docs, 1):
        run["documents"].append(_process_document(i, doc, security, page_text, buyer, store, run, emit,
                                                  provider, settings, use_cache))

    _finish(run, store, emit, t0)
    return run


def _process_document(i, doc, security, page_text, buyer, store, run, emit, provider=None, settings=None,
                      use_cache=True, linked=None):
    stages = []

    def stage(st):
        d = st.to_dict()
        stages.append((st, d))
        emit({"type": "stage", "doc_index": i, **d})
        return st

    v = stage(_timed(validate, doc, buyer, page_text))
    vend = stage(_timed(check_vendor, doc, store))
    vendor_id = vend.data.get("vendor_id")
    recon = None
    credit = None
    if vendor_id:
        stage(_timed(check_duplicates, doc, vendor_id, store))
        if doc.document_type == "credit_note":
            credit = stage(_timed(apply_credit_note, doc, vendor_id, store))
        elif doc.document_type == "invoice":
            if linked:                                   # the reviewer's choice, kept in the trace
                stage(StageResult("po_link", summary=f"{linked['reviewer']} linked {linked['po_number']}: "
                                                     f"{linked['note']}", data=linked))
            match = stage(_timed(match_po, doc, vendor_id, store, (linked or {}).get("po_number")))
            recon = stage(_timed(reconcile, doc, match))
    else:
        for name in ("duplicates", "po_match", "reconciliation"):
            stage(StageResult(name, summary="Skipped: vendor not identified", skipped=True))

    findings = [f for st, _ in stages for f in st.findings]
    if security.findings:
        findings = list(security.findings) + findings
    status, codes, ordered = decide(doc.document_type, findings)
    headline, explanation, next_action = explain(status, doc, ordered, vend.data, recon)
    dec = StageResult("decision", summary=f"{headline}: {', '.join(codes) or 'no issues'}",
                      data={"decision": status, "codes": codes, "explanation": explanation, "next_action": next_action})
    stage(dec)

    # ---- explanation: AI writes it from the facts above; checked, or the template stays
    facts = build_facts(status, doc, ordered, vend.data, buyer, {"explanation": explanation, "next_action": next_action})
    emit({"type": "stage_started", "doc_index": i, "stage": "explanation"})
    t = time.monotonic()
    nar = narrate(facts, provider=provider, settings=settings, use_cache=use_cache)
    exp = StageResult("explanation", ms=int((time.monotonic() - t) * 1000),
                      data={"source": nar["source"], "model": nar["model"], "note": nar["note"],
                            "vendor_email": nar["vendor_email"], "template_explanation": explanation})
    exp.summary = (("Written by AI and checked against the decision facts"
                    + (" (from cache)" if nar["note"] == "from cache" else "")) if nar["source"] == "ai"
                   else f"Template explanation ({nar['note']})")
    stage(exp)
    explanation, next_action = nar["explanation"], nar["next_action"]

    # ---- persist before the next document in the same file is checked
    with store.tx() as c:
        allocations = (recon.data.get("allocation") or {}) if recon and not recon.skipped else {}
        reason = "; ".join(codes)
        if vendor_id:
            store.record_document(c, vendor_id, doc, STATUS_FOR_DECISION[status], reason, run["run_id"], i, allocations)
        if status == CREDIT_APPLIED and credit is not None:
            ref = credit.data["referenced"]
            if credit.data.get("action") == "cancel_invoice":
                store.set_invoice_status(c, ref["invoice_id"], "CANCELLED", f"Reversed by credit note {doc.invoice_number}")
            elif credit.data.get("action") == "restore_po_balance":
                for po in (ref["po_numbers"] or "").split(";"):
                    if po:
                        c.execute("INSERT INTO allocations SELECT invoice_id, ?, ? FROM invoices WHERE run_id=? AND "
                                  "doc_index=?", (po, -abs(doc.total), run["run_id"], i))

    return {"doc_index": i, "document_type": doc.document_type, "invoice_number": doc.invoice_number,
            "invoice_date": doc.invoice_date, "vendor_name": vend.data.get("legal_name") or doc.vendor_name,
            "vendor_id": vendor_id, "total": doc.total, "total_display": inr(doc.total),
            "po_references": doc.po_references, "decision": status, "codes": codes, "headline": headline,
            "explanation": explanation, "next_action": next_action, "explanation_source": nar["source"],
            "vendor_email": nar["vendor_email"] if nar["vendor_email"]["body"] else None,
            "vendor_email_to": facts["vendor_email"] if nar["vendor_email"]["body"] else None,
            "security_hold": any(f.details.get("security_hold") for f in security.findings),
            "stages": [d for _, d in stages]}


PO_PROBLEMS = {"PO_NOT_FOUND", "PO_VENDOR_MISMATCH", "PO_CLOSED", "PO_NOT_IDENTIFIED", "PO_AMBIGUOUS"}


def relink_po(store, run_id, doc_index, po_number, note, reviewer, page_text=None, provider=None, settings=None):
    """A reviewer links a PO to an invoice held because its PO couldn't be identified. The document's checks run
    again with that PO (validation, vendor, duplicates, PO match, reconciliation, decision), from the fields
    already extracted: no new AI reading. The result replaces the held one; the link is recorded as a review.
    Caller holds the API lock. Returns the new document result."""
    from .extraction.schema import ExtractedDocument
    from .rules.model import Finding

    row = store.run(run_id)
    run = json.loads(row["result_json"])
    old = next(d for d in run["documents"] if d["doc_index"] == doc_index)
    stages = {s["stage"]: s for s in run["file_stages"]}
    doc = ExtractedDocument.model_validate(stages["extraction"]["data"]["documents"][doc_index - 1])
    sec = stages.get("security") or {}
    security = StageResult("security", summary=sec.get("summary", ""), data=sec.get("data", {}),
                           findings=[Finding(f["code"], f["message"], f.get("details") or {}, f.get("severity"))
                                     for f in sec.get("findings", [])])

    inv = store.conn.execute("SELECT * FROM invoices WHERE run_id=? AND doc_index=?", (run_id, doc_index)).fetchone()
    inv = dict(inv)
    linked = {"po_number": po_number, "note": note, "reviewer": reviewer, "at": _now(),
              "previous_decision": old["decision"], "previous_codes": old["codes"]}
    with store.tx() as c:                      # out of the way, so the duplicate check doesn't find it
        c.execute("DELETE FROM allocations WHERE invoice_id=?", (inv["invoice_id"],))
        c.execute("DELETE FROM invoices WHERE invoice_id=?", (inv["invoice_id"],))
    new = _process_document(doc_index, doc, security, page_text, store.buyer(), store, run, lambda e: None,
                            provider, settings or get_settings(), True, linked=linked)
    new_id = store.conn.execute("SELECT invoice_id FROM invoices WHERE run_id=? AND doc_index=?",
                                (run_id, doc_index)).fetchone()[0]
    with store.tx() as c:
        if inv["source"] != "pipeline":        # a sample stays a sample, and keeps when it arrived
            c.execute("UPDATE invoices SET source=?, created_at=? WHERE invoice_id=?",
                      (inv["source"], inv["created_at"], new_id))
        c.execute("UPDATE reviews SET invoice_id=? WHERE invoice_id=?", (new_id, inv["invoice_id"]))
        store.review(c, new_id, "link_po", f"Linked {po_number}: {note}", reviewer, inv["status"])
        run["documents"] = [new if d["doc_index"] == doc_index else d for d in run["documents"]]
        decisions = [d["decision"] for d in run["documents"]]
        run["summary"] = {**run.get("summary", {}), "decisions": decisions}
        store.save_run(c, run)
    return new


def _finish(run, store, emit, t0):
    run["status"] = "completed"
    run["finished_at"] = _now()
    run["seconds"] = round(time.monotonic() - t0, 2)
    decisions = [d["decision"] for d in run["documents"]]
    run["summary"] = {"decisions": decisions, "documents": len(decisions),
                      "total_value": round(sum(d["total"] or 0 for d in run["documents"] if d["document_type"] == "invoice"), 2),
                      "security_hold": any(d["security_hold"] for d in run["documents"])}
    with store.tx() as c:
        store.save_run(c, run)
    emit({"type": "run_finished", "run_id": run["run_id"], "summary": run["summary"],
          "documents": [{k: d.get(k) for k in ("doc_index", "decision", "codes", "headline", "explanation", "next_action",
                                               "explanation_source", "vendor_email", "vendor_email_to")}
                        for d in run["documents"]]})


def _finish_failed(run, store, ex, emit, t0):
    status, codes, ordered = decide("invoice", ex.findings)
    run["documents"].append({"doc_index": 1, "document_type": "unknown", "invoice_number": None, "invoice_date": None,
                             "vendor_name": None, "vendor_id": None, "total": None, "total_display": "-",
                             "po_references": [], "decision": status, "codes": codes, "headline": "Hold for review",
                             "explanation": ex.findings[0].message, "next_action": ex.findings[0].next_action,
                             "security_hold": False, "explanation_source": "template", "vendor_email": None,
                             "vendor_email_to": None, "stages": []})
    _finish(run, store, emit, t0)
