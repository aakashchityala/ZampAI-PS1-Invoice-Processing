"""HTTP API for the run view and the dashboard.

    POST /api/runs                 upload a PDF (or {"sample": "headline/01_..."}) -> {"run_id"}
    GET  /api/runs/{id}/events     Server-Sent Events: every stage as it finishes, then run_finished
    GET  /api/runs                 history       GET /api/runs/{id}       one run, every stage
    GET  /api/runs/{id}/pdf        the original file
    GET  /api/documents            every invoice on file, for the dashboard
    GET  /api/stats  /api/pos  /api/samples  /api/health
    GET  /api/vendors              the vendor master     POST /api/vendors   add a vendor (validated, see vendors.py)
    PUT  /api/vendors/{id}         edit (GSTIN fixed; bank changes need a verification note)
    DELETE /api/vendors/{id}       only with no invoices or POs; otherwise block it
    GET  /api/vendors/{id}/changes the change log
    PUT  /api/pos/{po}             edit, only before any invoice uses or quotes it
    POST /api/pos/{po}/close|reopen  with a reason
    DELETE /api/pos/{po}           only if no invoice uses or quotes it; otherwise close it
    GET  /api/pos/new              next PO number         POST /api/pos       raise a PO (validated, see purchase_orders.py)
    POST /api/documents/{invoice_id}/review   a person approves or rejects a held invoice
    GET  /api/documents/{invoice_id}/po-candidates   open POs a held invoice could belong to
    POST /api/documents/{invoice_id}/link-po  a person links one; the checks run again with it
    POST /api/runs/{id}/documents/{i}/email-sent     record that the drafted email was sent by hand
    POST /api/runs/{id}/documents/{i}/send-email     send it for real, to the demo inbox (see mailer.py)
    POST /api/reset                restore the demo state

Runs are processed one at a time, in arrival order, because each invoice can change PO balances
that the next one is checked against (split billing, credit notes).
"""
import asyncio
import csv
import json
import os
import shutil
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from . import mailer, purchase_orders as po_master, vendors as vendor_master
from . import samples as sample_invoices
from .config import REPO_ROOT, get_settings
from .db import Store
from .extraction.pdf_reader import read_pdf
from .extraction.providers import make_provider
from .pipeline import PO_PROBLEMS, process_file, relink_po

SETTINGS = get_settings()
UPLOADS = Path(os.getenv("UPLOAD_DIR", REPO_ROOT / ".data" / "uploads"))
STAGE_DELAY_MS = int(os.getenv("DEMO_STAGE_DELAY_MS", "350"))   # stream pacing so cached runs are watchable
SAMPLE_PDFS = UPLOADS.parent / "samples"          # the sample invoices' PDFs, printed again on every reset
MAX_UPLOAD_MB = 15
EXPECTED = {(r["file"], int(r["doc_index"])): r for r in csv.DictReader(open(SETTINGS.test_invoices_dir /
                                                                                "expected_outcomes.csv"))}

store = Store()
lock = threading.Lock()            # one pipeline run at a time; also guards the shared SQLite connection
jobs = {}                          # run_id -> Job (in memory; finished runs are also in the database)

@asynccontextmanager
async def lifespan(_app):
    ai_status()                    # start the AI check at boot, so the header knows by the time the page loads
    with lock:                     # a fresh database (every Render deploy) gets its sample invoices
        refresh_samples()
    yield


def refresh_samples():
    """Caller holds the lock. Loads the samples when missing, and replaces samples saved by an older version
    (plain rows with no run, so no PDF or steps). Invoices you processed are left alone."""
    docs = [d for d in store.documents() if d["source"] == "sample"]
    if docs and all(d["run_id"] for d in docs):
        return
    if not store.vendor("V201"):   # a database from before sample data existed: Reset demo loads everything
        print("sample invoices: not loaded (database predates them); press Reset demo", flush=True)
        return
    with store.tx() as c:
        for d in docs:
            c.execute("DELETE FROM allocations WHERE invoice_id=?", (d["invoice_id"],))
            c.execute("DELETE FROM invoices WHERE invoice_id=?", (d["invoice_id"],))
    load_samples()


def load_samples():
    """Caller holds the lock. Prints the sample invoices and runs them through the pipeline (no AI call)."""
    t = time.monotonic()
    results = sample_invoices.load(store, SETTINGS, store.data_dir, SAMPLE_PDFS)
    off = {k: v for k, v in results.items() if v[0] != v[1]}
    print(f"sample invoices: {len(results)} processed in {time.monotonic() - t:.1f}s"
          + (f"; unexpected decisions {off}" if off else ""), flush=True)
    return results


app = FastAPI(title="Invoice Processing Agent", version="1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "*").split(","), allow_methods=["*"],
                   allow_headers=["*"])


class Job:
    def __init__(self, run_id, file_name):
        self.run_id, self.file_name = run_id, file_name
        self.events, self.done, self.result = [], False, None
        self.created = time.time()
        # When each event may be shown. Stage events are spaced STAGE_DELAY_MS apart so a cached run is
        # watchable. The times are fixed per run, not per viewer, so a viewer who leaves and comes back
        # gets everything already due at once and only waits for the rest: the run carries on without them.
        self.release_at = []

    def emit(self, e):
        now = time.time()
        last = self.release_at[-1] if self.release_at else now
        gap = STAGE_DELAY_MS / 1000 if e.get("type") == "stage" else 0
        self.release_at.append(max(now, last + gap))
        self.events.append(dict(e, t=round(now - self.created, 3)))


def _provider(source_name):
    if SETTINGS.llm_provider == "replay" and source_name is None:
        raise HTTPException(400, "Replay mode only knows the test invoices; pick a sample or set LLM_PROVIDER")
    return None if SETTINGS.llm_provider != "replay" else make_provider(SETTINGS, "replay")


def _worker(job, path, source_name):
    try:
        with lock:
            job.result = process_file(path, store=store, settings=SETTINGS, source_name=source_name,
                                      provider=_provider(source_name), on_event=job.emit, file_name=job.file_name,
                                      run_id=job.run_id)
        if job.result.get("replayed"):
            job.emit({"type": "run_finished", "run_id": job.result["run_id"], "replayed": True})
    except Exception as e:                                          # noqa: BLE001 - shown in the run view
        job.emit({"type": "error", "message": f"{type(e).__name__}: {e}"})
    finally:
        job.done = True


def _start(path, file_name, source_name):
    run_id = uuid.uuid4().hex[:10]
    job = Job(run_id, file_name)
    jobs[run_id] = job
    threading.Thread(target=_worker, args=(job, path, source_name), daemon=True).start()
    return {"run_id": run_id, "file_name": file_name}


def _load_run(run_id):
    with lock:
        r = store.run(run_id)
        if not r:
            raise HTTPException(404, "run not found")
        run = json.loads(r["result_json"])
        vendors = {d["vendor_id"]: store.vendor(d["vendor_id"]) for d in run["documents"] if d.get("vendor_id")}
        now = dict(store.conn.execute("SELECT doc_index, status FROM invoices WHERE run_id=?", (run["run_id"],)).fetchall())
    for d in run["documents"]:
        d["status_now"] = now.get(d["doc_index"], d["decision"])     # a person may have changed it since
        exp = EXPECTED.get((run.get("source_name") or "", d["doc_index"]))
        d["expected"] = exp["expected_decision"] if exp else None
        _current_vendor(d, vendors.get(d.get("vendor_id")))
    return run


def _current_vendor(d, v):
    """A run is stored as it was decided. Shown (and emailed) with the vendor master as it is now: a renamed
    vendor shows its new name, and a vendor email goes to the remittance address on file today, never an old one."""
    if not v:
        return
    old, new = d.get("vendor_name") or "", v["legal_name"]
    if old and old != new:
        for k in ("explanation", "next_action", "headline"):
            if isinstance(d.get(k), str):
                d[k] = d[k].replace(old, new)
        if d.get("vendor_email"):
            d["vendor_email"] = {k: (x.replace(old, new) if isinstance(x, str) else x) for k, x in d["vendor_email"].items()}
    d["vendor_name"] = new
    if d.get("vendor_email_to"):
        d["vendor_email_to"] = v["remit_email"]


# ----------------------------------------------------------------------------------------- runs

@app.post("/api/runs")
async def create_run(file: UploadFile | None = File(None), sample: str | None = Form(None)):
    if sample:
        path = (SETTINGS.test_invoices_dir / sample).resolve()
        if SETTINGS.test_invoices_dir.resolve() not in path.parents or not path.is_file():
            raise HTTPException(404, "unknown sample")
        return _start(path, path.name, sample)
    if file is None:
        raise HTTPException(400, "send a PDF file or a sample name")
    data = await file.read()
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"file is larger than {MAX_UPLOAD_MB} MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(415, "only PDF files are accepted")
    UPLOADS.mkdir(parents=True, exist_ok=True)
    tmp = UPLOADS / f"incoming-{uuid.uuid4().hex}.pdf"
    tmp.write_bytes(data)
    try:
        sha = read_pdf(tmp).sha256
    except Exception as e:                                          # noqa: BLE001
        tmp.unlink(missing_ok=True)
        raise HTTPException(422, f"could not open the PDF: {e}") from e
    path = UPLOADS / f"{sha}.pdf"
    shutil.move(tmp, path)
    name = Path(file.filename or "upload.pdf").name
    # An upload that is byte-identical to a test invoice can use the answer key in replay mode.
    source = next((str(p.relative_to(SETTINGS.test_invoices_dir)) for p in SETTINGS.test_invoices_dir.rglob("*.pdf")
                   if p.stat().st_size == len(data) and p.read_bytes() == data), None)
    return _start(path, name, source)


@app.get("/api/runs/{run_id}/events")
async def run_events(run_id: str):
    job = jobs.get(run_id)
    if job is None:
        raise HTTPException(404, "no live run with this id (it may have finished before a restart)")

    async def stream():
        sent = 0
        last = time.time()
        while True:
            while sent < len(job.events):
                wait = job.release_at[sent] - time.time()      # viewer pacing only; recorded timings are real
                if wait > 0:
                    await asyncio.sleep(wait)
                # `now`: how long the run has been going as this is sent, so the page can show true elapsed
                # time for a running step (e.g. after coming back to a run that kept going without you).
                e = dict(job.events[sent], now=round(time.time() - job.created, 2))
                yield f"data: {json.dumps(e, default=str, ensure_ascii=False)}\n\n"
                sent += 1
                last = time.time()
            if job.done and sent >= len(job.events):
                yield "event: end\ndata: {}\n\n"
                return
            if time.time() - last > 15:
                yield ": keep-alive\n\n"
                last = time.time()
            await asyncio.sleep(0.1)
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/runs")
def list_runs():
    with lock:
        rows = store.runs()
    return [{k: r[k] for k in ("run_id", "file_name", "started_at", "finished_at", "status", "mode", "provider",
                               "model", "seconds")} | {"summary": json.loads(r["summary"] or "{}")} for r in rows]


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    job = jobs.get(run_id)
    if job and job.result and job.result.get("replayed"):
        run_id = job.result["run_id"]
    return _load_run(run_id)


@app.get("/api/runs/{run_id}/pdf")
def run_pdf(run_id: str):
    p = _pdf_path(_load_run(run_id))
    if not p:
        raise HTTPException(404, "original file not kept")
    return FileResponse(p, media_type="application/pdf")


def _pdf_path(run):
    up = UPLOADS / f"{run['sha256']}.pdf"
    if up.exists():
        return up
    for p in [SAMPLE_PDFS / run["file_name"], *SETTINGS.test_invoices_dir.rglob("*.pdf"),
              *(REPO_ROOT / "05_external_pack" / "invoices").glob("*.pdf")]:
        if p.exists() and p.name == run["file_name"] and read_pdf(p).sha256 == run["sha256"]:
            return p
    return None


# ----------------------------------------------------------------------------------------- dashboard

@app.get("/api/documents")
def documents():
    with lock:
        return store.documents()


AGING = ((1, 15), (16, 30), (31, 45), (46, None))       # days overdue, as accounting tools bucket them


def payables(all_docs):
    """What Kestrel owes: approved invoices not yet paid, split into not yet due and overdue (by how long).
    Due date = invoice date + the vendor's payment terms, against the processing date."""
    from datetime import date, timedelta

    from .rules.config import processing_date
    today = processing_date()
    current, buckets, count, items = 0.0, [0.0] * len(AGING), 0, []
    for d in all_docs:
        if d["status"] != "APPROVED" or d["document_type"] != "invoice" or not d["total"]:
            continue
        count += 1
        try:
            due = date.fromisoformat(d["invoice_date"]) + timedelta(days=d["payment_terms_days"] or 30)
        except (TypeError, ValueError):
            due = today                                  # no readable date: treat as due today, not overdue
        late = (today - due).days
        bucket = None
        if late <= 0:
            current += d["total"]
        else:
            i = next(i for i, (lo, hi) in enumerate(AGING) if hi is None or late <= hi)
            buckets[i] += d["total"]
            bucket = _bucket_label(AGING[i])
        items.append({"invoice_id": d.get("invoice_id"), "group": "b" if late > 0 else "a", "bucket": bucket,
                      "due": due.isoformat(), "days": max(late, 0)})
    return {"total": round(current + sum(buckets), 2), "current": round(current, 2),
            "overdue": round(sum(buckets), 2), "count": count, "as_of": today.isoformat(), "items": items,
            "aging": [{"label": _bucket_label(b), "amount": round(a, 2)} for b, a in zip(AGING, buckets)]}


def _bucket_label(b):
    lo, hi = b
    return f"{lo}-{hi} days" if hi else f"Over {lo - 1} days"


HOLD_AGING = ((0, 2), (3, 7), (8, 15), (16, None))      # days since the invoice was put on hold
HOLD_NEW_DAYS = 2                                        # a reviewer should pick a hold up within this


def on_hold(all_docs):
    """Invoices waiting for a person (held by the pipeline, or on hold in the history), by how long they have
    waited: a growing old pile means reviewers are the bottleneck and vendors are not being paid."""
    from datetime import date

    from .rules.config import processing_date
    today = processing_date()
    new, buckets, count, items = 0.0, [0.0] * len(HOLD_AGING), 0, []
    for d in all_docs:
        if d["status"] not in ("NEEDS_REVIEW", "ON_HOLD") or d["document_type"] != "invoice":
            continue
        count += 1
        try:
            waited = max(0, (today - date.fromisoformat((d["created_at"] or "")[:10])).days)
        except ValueError:
            waited = 0
        amount = d["total"] or 0
        if waited <= HOLD_NEW_DAYS:
            new += amount
        i = next(i for i, (lo, hi) in enumerate(HOLD_AGING) if hi is None or waited <= hi)
        buckets[i] += amount
        items.append({"invoice_id": d.get("invoice_id"), "group": "a" if waited <= HOLD_NEW_DAYS else "b",
                      "bucket": _bucket_label(HOLD_AGING[i]), "days": waited})
    total = sum(buckets)
    return {"total": round(total, 2), "new": round(new, 2), "old": round(total - new, 2), "count": count,
            "new_days": HOLD_NEW_DAYS, "as_of": today.isoformat(), "items": items,
            "aging": [{"label": _bucket_label(b), "amount": round(a, 2)} for b, a in zip(HOLD_AGING, buckets)]}


@app.get("/api/stats")
def stats():
    with lock:
        docs = [d for d in store.documents() if d["source"] in ("pipeline", "sample")]   # history is context only
        runs = store.runs()
    by = {}
    for d in docs:
        by[d["status"]] = by.get(d["status"], 0) + 1
    auto = sum(1 for d in docs if d["status"] in ("APPROVED", "CREDIT_APPLIED", "REJECTED") and not d["review_action"])
    approved_value = sum(d["total"] or 0 for d in docs if d["status"] == "APPROVED" and d["document_type"] == "invoice")
    held_value = sum(d["total"] or 0 for d in docs if d["status"] in ("NEEDS_REVIEW",))
    sample_runs = {d["run_id"] for d in docs if d["source"] == "sample"}     # instant, not a real reading time
    secs = [r["seconds"] for r in runs if r["seconds"] is not None and r["run_id"] not in sample_runs]
    return {"documents": len(docs), "runs": len(runs), "by_status": by,
            "straight_through_pct": round(auto / len(docs) * 100, 1) if docs else None,
            "approved_value": round(approved_value, 2), "held_value": round(held_value, 2),
            "median_seconds": sorted(secs)[len(secs) // 2] if secs else None,
            "security_holds": sum(1 for d in docs if d["security_hold"]),
            "payables": payables(docs), "on_hold": on_hold(docs)}     # same invoices as the counts above


@app.get("/api/pos")
def pos():
    with lock:
        return store.all_pos()


@app.get("/api/pos/new")
def new_po():
    from .rules.config import processing_date
    with lock:
        existing = [r[0] for r in store.conn.execute("SELECT po_number FROM purchase_orders")]
    return {"po_number": po_master.next_number(existing), "today": processing_date().isoformat(),
            "gst_rates": list(po_master.GST_RATES)}


@app.post("/api/pos", status_code=201)
def add_po(body: dict):
    with lock:
        try:
            po, lines = po_master.clean(body, store)
        except po_master.POError as e:
            raise HTTPException(422, {"message": "Fix the highlighted fields", "fields": e.errors}) from e
        with store.tx() as c:
            store.add_po(c, po, lines)
        out = store.po(po["po_number"])
        out["vendor_name"] = store.vendor(po["vendor_id"])["legal_name"]
        return out


class POAction(BaseModel):
    note: str = ""
    changed_by: str = "AP reviewer"


@app.post("/api/pos/{po_number}/close")
def close_po(po_number: str, body: POAction):
    return _set_po_status(po_number, "CLOSED", body)


@app.post("/api/pos/{po_number}/reopen")
def reopen_po(po_number: str, body: POAction):
    return _set_po_status(po_number, "OPEN", body)


def _set_po_status(po_number, status, body):
    """POs are closed or reopened, never edited: the PO is what procurement approved, and invoices must fit it."""
    note = body.note.strip()
    if len(note) < 3:
        raise HTTPException(400, "say why, so the change is auditable")
    with lock:
        po = store.po(po_number)
        if not po:
            raise HTTPException(404, "PO not found")
        if po["status"] == status:
            raise HTTPException(409, f"{po['po_number']} is already {status.lower()}")
        if status == "OPEN" and po["remaining"] <= 0.5:
            raise HTTPException(409, f"{po['po_number']} is fully billed; raise a new PO instead of reopening it")
        with store.tx() as c:
            store.set_po_status(c, po["po_number"], status, note, body.changed_by)
        return store.po(po["po_number"])


@app.put("/api/pos/{po_number}")
def edit_po(po_number: str, body: dict):
    """Fix a PO before any invoice is checked against it (a wrong date, rate or line). Once one is, it is frozen:
    raising the PO to fit an invoice would defeat the check, so it can only be closed and a new one raised."""
    note = str(body.get("note") or "").strip()
    with lock:
        po = store.po(po_number)
        if not po:
            raise HTTPException(404, "PO not found")
        n = store.po_usage(po["po_number"])
        if n:
            raise HTTPException(409, f"{po['po_number']} has {n} invoice{'' if n == 1 else 's'} against it, so it can't "
                                     "be changed (that would move the goalposts for an invoice already checked). "
                                     "Close it and raise a new PO instead.")
        try:
            new, lines = po_master.clean(body, store, editing=po["po_number"])
        except po_master.POError as e:
            errs = dict(e.errors)
            if len(note) < 3:
                errs["note"] = "Say what was wrong"
            raise HTTPException(422, {"message": "Fix the highlighted fields", "fields": errs}) from e
        if len(note) < 3:
            raise HTTPException(422, {"message": "Fix the highlighted fields", "fields": {"note": "Say what was wrong"}})
        changes = po_master.describe_changes(po, new, po["lines"], lines)
        if not changes:
            raise HTTPException(422, {"message": "Nothing changed", "fields": {}})
        new["status"] = po["status"]
        with store.tx() as c:
            store.replace_po(c, new, lines)
            store.log_po(c, po["po_number"], "edit", f"{note} ({'; '.join(changes)})",
                         str(body.get("changed_by") or "AP reviewer"))
        out = store.po(po["po_number"])
        out["vendor_name"] = store.vendor(out["vendor_id"])["legal_name"]
        out["changed"] = changes
        return out


@app.delete("/api/pos/{po_number}")
def delete_po(po_number: str):
    """Only a PO raised by mistake: no invoice of any status uses or quotes it. Otherwise close it."""
    with lock:
        po = store.po(po_number)
        if not po:
            raise HTTPException(404, "PO not found")
        n = store.po_usage(po["po_number"])
        if n:
            raise HTTPException(409, f"{po['po_number']} has {n} invoice{'' if n == 1 else 's'} against it, so deleting "
                                     "it would break the audit trail. Close it instead.")
        with store.tx() as c:
            store.delete_po(c, po["po_number"])
    return {"ok": True}


@app.get("/api/pos/{po_number}/changes")
def po_changes(po_number: str):
    with lock:
        return {"usage": store.po_usage(po_number), "changes": store.po_changes(po_number)}


@app.get("/api/vendors")
def vendors():
    with lock:
        rows = store.vendors()
        open_pos = {}
        for p in store.all_pos():
            if p["status"] == "OPEN":
                open_pos[p["vendor_id"]] = open_pos.get(p["vendor_id"], 0) + 1
    return sorted(({**v, "open_pos": open_pos.get(v["vendor_id"], 0)} for v in rows), key=lambda v: v["vendor_id"])


@app.post("/api/vendors", status_code=201)
def add_vendor(body: dict):
    with lock:
        existing = store.vendors()
        try:
            v = vendor_master.clean(body, existing, store.buyer()["gstin"])
        except vendor_master.VendorError as e:
            raise HTTPException(422, {"message": "Fix the highlighted fields", "fields": e.errors}) from e
        v["vendor_id"] = vendor_master.next_id(existing)
        with store.tx() as c:
            store.add_vendor(c, v)
        return store.vendor(v["vendor_id"])


@app.put("/api/vendors/{vendor_id}")
def edit_vendor(vendor_id: str, body: dict):
    with lock:
        current = store.vendor(vendor_id)
        if not current:
            raise HTTPException(404, "vendor not found")
        try:
            new, changes, note = vendor_master.update(body, current, store.vendors(), store.buyer()["gstin"])
        except vendor_master.VendorError as e:
            msg = e.errors.pop("form", None) or "Fix the highlighted fields"
            raise HTTPException(422, {"message": msg, "fields": e.errors}) from e
        with store.tx() as c:
            store.update_vendor(c, new, changes, note, str(body.get("changed_by") or "AP reviewer"))
        return {**store.vendor(vendor_id), "changed": [k for k, _, _ in changes]}


@app.get("/api/vendors/{vendor_id}/changes")
def vendor_changes(vendor_id: str):
    with lock:
        rows = store.vendor_changes(vendor_id)
        usage = store.vendor_usage(vendor_id)
    return {"usage": usage, "changes": [{**r, "field_label": vendor_master.LABELS.get(r["field"], r["field"]),
                                         "old_value": vendor_master.masked(r["field"], r["old_value"]),
                                         "new_value": vendor_master.masked(r["field"], r["new_value"])} for r in rows]}


@app.delete("/api/vendors/{vendor_id}")
def delete_vendor(vendor_id: str):
    """Only a vendor with nothing on file (added by mistake, say). Anyone else has history that must stay
    auditable, so they are blocked instead."""
    with lock:
        if not store.vendor(vendor_id):
            raise HTTPException(404, "vendor not found")
        u = store.vendor_usage(vendor_id)
        if u["invoices"] or u["pos"]:
            parts = [f"{n} {w}{'' if n == 1 else 's'}" for n, w in ((u["invoices"], "invoice"), (u["pos"], "PO")) if n]
            raise HTTPException(409, f"{vendor_id} has {' and '.join(parts)} on file, so deleting it would break the "
                                     "audit trail. Block the vendor instead.")
        with store.tx() as c:
            c.execute("DELETE FROM vendors WHERE vendor_id=?", (vendor_id,))
            c.execute("DELETE FROM vendor_changes WHERE vendor_id=?", (vendor_id,))
    return {"ok": True}


@app.get("/api/samples")
def samples():
    out = []
    for (f, i), r in EXPECTED.items():
        if i == 1:
            out.append({"file": f, "group": f.split("/")[0], "name": Path(f).stem,
                        "expected": ";".join(EXPECTED[(f, j)]["expected_decision"] for j in (1, 2, 3)
                                             if (f, j) in EXPECTED),
                        "scenario": r["scenario"], "vendor": r["vendor_name"], "number": r["number"],
                        "total": float(r["printed_total"] or 0), "scanned": r["is_scanned"] == "yes",
                        "order": int(r["demo_order"] or 99)})
    return sorted(out, key=lambda x: (x["group"] != "headline", x["order"], x["file"]))


class Review(BaseModel):
    action: str            # approve | reject | hold
    note: str = ""
    reviewer: str = "AP reviewer"


@app.post("/api/documents/{invoice_id}/review")
def review(invoice_id: int, body: Review):
    if body.action not in ("approve", "reject", "hold"):
        raise HTTPException(400, "action must be approve, reject or hold")
    with lock:
        inv = store.invoice(invoice_id)
        if not inv:
            raise HTTPException(404, "invoice not found")
        signing_off = body.action == "approve" and inv["status"] == "APPROVED"
        if signing_off and not body.note.strip():          # a person confirming what the checks passed
            body.note = "Signed off: all checks passed"
        if not body.note.strip():
            raise HTTPException(400, "a reason is required so the decision is auditable")
        # what a person may do from each status: stop an approved invoice (hold or reject), decide a held one.
        # A rejected one is never paid anyway: the rules reject only hard errors, so the vendor must send a
        # corrected invoice or a credit note. Paid and credited documents are history.
        # hold on a held invoice parks it with a reason ("waiting for the GRN"): it stays held, the note is recorded
        allowed = {"APPROVED": ("approve", "hold", "reject"), "NEEDS_REVIEW": ("approve", "hold", "reject")}.get(inv["status"], ())
        if signing_off and _last_review(invoice_id) == "approve":
            raise HTTPException(409, "already approved by a reviewer")
        if inv["document_type"] != "invoice" or body.action not in allowed:
            what = {"approve": "approved", "reject": "rejected", "hold": "put on hold"}[body.action]
            raise HTTPException(409, f"a {inv['status'].lower().replace('_', ' ')} {inv['document_type'].replace('_', ' ')} "
                                     f"can't be {what}")
        vendor = store.vendor(inv["vendor_id"]) or {}
        if body.action == "approve" and vendor.get("status") == "BLOCKED":
            raise HTTPException(409, f"{vendor['legal_name']} is blocked ({vendor['status_reason']}): unblock the "
                                     "vendor first, or reject the invoice")
        new = {"approve": "APPROVED", "reject": "REJECTED", "hold": "NEEDS_REVIEW"}[body.action]
        reason = (f"Held by a reviewer: {body.note.strip()}" if body.action == "hold"
                  else f"Reviewed: {body.note.strip()}")
        with store.tx() as c:
            store.review(c, invoice_id, body.action, body.note.strip(), body.reviewer, inv["status"])
            store.set_invoice_status(c, invoice_id, new, reason)
        return store.invoice(invoice_id)


def _linkable(invoice_id):
    """The held invoice, if a person may link a PO to it: held because its PO couldn't be identified."""
    inv = store.invoice(invoice_id)
    if not inv:
        raise HTTPException(404, "invoice not found")
    codes = set((inv["status_reason"] or "").split("; "))
    if inv["status"] != "NEEDS_REVIEW" or inv["document_type"] != "invoice" or not inv["run_id"]:
        raise HTTPException(409, "only a held invoice that went through the app can have a PO linked")
    if not codes & PO_PROBLEMS:
        raise HTTPException(409, "this invoice's PO was identified; approve or reject it instead")
    return inv


@app.get("/api/documents/{invoice_id}/po-candidates")
def po_candidates(invoice_id: int):
    """Open POs of the same vendor with money left, best fit first: enough left for the invoice, then closest."""
    with lock:
        inv = _linkable(invoice_id)
        total = inv["total"] or 0
        out = []
        for p in store.open_pos_for_vendor(inv["vendor_id"]):
            if p["remaining"] <= 0:
                continue
            out.append({"po_number": p["po_number"], "description": p["description"], "po_date": p["po_date"],
                        "total": p["total"], "remaining": p["remaining"], "fits": p["remaining"] >= total - 1,
                        "dated_after_invoice": bool(inv["invoice_date"] and p["po_date"] > inv["invoice_date"]),
                        "lines": [l["description"] for l in p["lines"]][:3]})
    out.sort(key=lambda c: (not c["fits"], c["dated_after_invoice"], abs(c["remaining"] - total)))
    return {"invoice_id": invoice_id, "vendor_id": inv["vendor_id"], "total": total,
            "quoted": inv["po_numbers"], "candidates": out}


class LinkPO(BaseModel):
    po_number: str
    note: str = ""
    reviewer: str = "AP reviewer"


@app.post("/api/documents/{invoice_id}/link-po")
def link_po(invoice_id: int, body: LinkPO):
    if not body.note.strip():
        raise HTTPException(400, "a reason is required so the link is auditable")
    with lock:
        inv = _linkable(invoice_id)
        po = store.po(body.po_number.strip())
        if not po or po["vendor_id"] != inv["vendor_id"] or po["status"] != "OPEN":
            raise HTTPException(400, "choose one of this vendor's open POs")
        path = _pdf_path(json.loads(store.run(inv["run_id"])["result_json"]))    # (the lock is already held)
        page_text = None
        if path:
            pdf = read_pdf(path)
            page_text = "\n".join(p.text for p in pdf.pages) if pdf.mode == "text" else None
        provider = make_provider(SETTINGS, "replay") if SETTINGS.llm_provider == "replay" else None
        doc = relink_po(store, inv["run_id"], inv["doc_index"], po["po_number"], body.note.strip(),
                        body.reviewer, page_text=page_text, provider=provider, settings=SETTINGS)
        jobs.pop(inv["run_id"], None)              # the live copy of this run is out of date now
    return {"decision": doc["decision"], "codes": doc["codes"], "headline": doc["headline"], "run_id": inv["run_id"]}


def _last_review(invoice_id):
    r = store.conn.execute("SELECT action FROM reviews WHERE invoice_id=? ORDER BY rowid DESC LIMIT 1",
                           (invoice_id,)).fetchone()
    return r[0] if r else None


class EmailSent(BaseModel):
    to_address: str
    subject: str


@app.post("/api/runs/{run_id}/documents/{doc_index}/email-sent")
def email_sent(run_id: str, doc_index: int, body: EmailSent):
    with lock:
        with store.tx() as c:
            store.mark_email_sent(c, run_id, doc_index, body.to_address, body.subject)
    return {"ok": True}


@app.post("/api/runs/{run_id}/documents/{doc_index}/send-email")
def send_email(run_id: str, doc_index: int):
    """Sends the draft saved with the decision. The browser only names the document, never the text,
    so a public link can't be used to send arbitrary email. Each document's email is sent at most once."""
    run = get_run(run_id)                       # a replayed run resolves to the run it replays
    run_id = run["run_id"]
    doc = next((d for d in run["documents"] if d["doc_index"] == doc_index), None)
    email = (doc or {}).get("vendor_email") or {}
    if not doc or not email.get("body") or not doc.get("vendor_email_to"):
        raise HTTPException(404, "no vendor email drafted for this document")
    with lock:
        if store.email_sent_at(run_id, doc_index):
            raise HTTPException(409, "this email was already sent")
    try:
        delivered = mailer.send(doc["vendor_email_to"], email["subject"], email["body"])
    except mailer.MailError as e:
        raise HTTPException(502, str(e)) from e
    with lock:
        with store.tx() as c:
            store.mark_email_sent(c, run_id, doc_index, doc["vendor_email_to"], email["subject"])
    return {"ok": True, "delivered_to": delivered}


@app.post("/api/reset")
def reset():
    if any(not j.done for j in jobs.values()):
        raise HTTPException(409, "a run is in progress")
    with lock:
        store.reset()
        jobs.clear()
        load_samples()
    return {"ok": True}


@app.get("/api/codes")
def codes():
    from .rules.model import CODES, severity_of
    return {k: {"severity": severity_of(k), "title": v[1]} for k, v in CODES.items()}


# Whether the AI service really answers, checked with a one-token request at startup and then at most every
# 10 minutes (every minute while it is failing), so the header can warn before anyone uploads an invoice.
AI_RECHECK_S, AI_RETRY_S = 600, 60
REASONS = {"auth": "API key missing or rejected", "billing": "AI credit used up", "quota": "AI quota used up",
           "model_unavailable": "AI model not available", "busy": "AI service overloaded"}
ai = {"state": "unchecked", "reason": "", "at": 0.0}
ai_lock = threading.Lock()


def check_ai():
    if SETTINGS.llm_provider == "replay":
        ai.update(state="ok", reason="", at=time.time())
        return
    try:
        make_provider(SETTINGS).ping()
        ai.update(state="ok", reason="", at=time.time())
    except Exception as e:                       # noqa: BLE001 - any failure means "not usable right now"
        kind = getattr(e, "kind", "transient")
        ai.update(state="down", reason=REASONS.get(kind, "AI service not responding"), at=time.time())
    finally:
        ai_lock.release()


def ai_status():
    """Starts a check in the background when due; never makes the caller wait for it."""
    due = ai["state"] == "unchecked" or time.time() - ai["at"] > (AI_RETRY_S if ai["state"] == "down" else AI_RECHECK_S)
    if due and ai_lock.acquire(blocking=False):
        if ai["state"] == "unchecked":
            ai["state"] = "checking"
        threading.Thread(target=check_ai, daemon=True).start()
    return {"state": ai["state"], "reason": ai["reason"]}


@app.get("/api/health")
def health():
    s = SETTINGS
    model = {"anthropic": s.anthropic_model, "gemini": (s.gemini_models or ["?"])[0], "replay": "answer key"}
    with lock:
        b = store.buyer()
    return {"ok": True, "provider": s.llm_provider, "model": model.get(s.llm_provider),
            "narrator": s.narrator_model if s.ai_explanations else None, "stage_delay_ms": STAGE_DELAY_MS,
            "buyer": {"name": b["name"], "gstin": b["gstin"]}, "ai": ai_status(),
            "email": {"send": bool(mailer.method()), "to": mailer.settings()["to"]}}

# Serve the built frontend from the same server when it exists (one URL for the demo).
_dist = REPO_ROOT / "frontend" / "dist"
if _dist.exists():
    from fastapi.staticfiles import StaticFiles

    @app.get("/")
    def index():
        return FileResponse(_dist / "index.html")
    app.mount("/", StaticFiles(directory=_dist, html=True), name="frontend")
