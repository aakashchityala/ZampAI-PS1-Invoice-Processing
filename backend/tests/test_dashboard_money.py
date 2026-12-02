"""Dashboard money cards: what Kestrel owes (by due date) and what is on hold (by how long it has waited)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.api import on_hold, payables  # noqa: E402


def doc(status, total, invoice_date="2026-11-01", terms=30, created="2026-11-30 10:00:00", kind="invoice"):
    return {"status": status, "total": total, "invoice_date": invoice_date, "payment_terms_days": terms,
            "created_at": created, "document_type": kind}


def test_payables_split_by_due_date(monkeypatch):
    monkeypatch.setenv("PROCESSING_DATE", "2026-12-02")
    p = payables([
        doc("APPROVED", 100, "2026-11-20"),            # due 20 Dec: current
        doc("APPROVED", 200, "2026-10-29"),            # due 28 Nov: 4 days late
        doc("APPROVED", 300, "2026-09-01"),            # due 1 Oct: 62 days late
        doc("PAID", 999), doc("NEEDS_REVIEW", 999), doc("APPROVED", 999, kind="credit_note"),
    ])
    assert (p["total"], p["current"], p["overdue"], p["count"]) == (600, 100, 500, 3)
    assert [a["amount"] for a in p["aging"]] == [200, 0, 0, 300]
    # each invoice says which part of the card it is in, so the card can list them
    assert [(i["group"], i["bucket"], i["days"]) for i in p["items"]] == [("a", None, 0), ("b", "1-15 days", 4),
                                                                          ("b", "Over 45 days", 62)]


def test_on_hold_split_by_waiting_time(monkeypatch):
    monkeypatch.setenv("PROCESSING_DATE", "2026-12-02")
    h = on_hold([
        doc("NEEDS_REVIEW", 100, created="2026-12-02 09:00:00"),   # today
        doc("NEEDS_REVIEW", 200, created="2026-11-27 09:00:00"),   # 5 days
        doc("ON_HOLD", 300, created="2026-11-18"),                 # history hold, 14 days
        doc("APPROVED", 999), doc("REJECTED", 999),
    ])
    assert (h["total"], h["new"], h["old"], h["count"]) == (600, 100, 500, 3)
    assert [a["amount"] for a in h["aging"]] == [100, 200, 300, 0]


def test_sample_invoices_fill_the_dashboard_and_survive_reset(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import api, db
    monkeypatch.setenv("PROCESSING_DATE", "2026-12-02")
    monkeypatch.setattr(api, "store", db.Store(tmp_path / "ap.db"))
    monkeypatch.setattr(api, "SAMPLE_PDFS", tmp_path / "samples")
    c = TestClient(api.app)
    for _ in range(2):                                   # Reset demo, twice: they come back each time
        assert c.post("/api/reset").json()["ok"]
        s = c.get("/api/stats").json()
        assert s["documents"] == 9 and s["security_holds"] == 1 and s["median_seconds"] is None
        assert s["by_status"] == {"APPROVED": 4, "NEEDS_REVIEW": 4, "REJECTED": 1}
        # 4 approved samples; the 2 approved history invoices are not counted
        assert s["payables"]["count"] == 4 and s["payables"]["overdue"] > 0 and s["payables"]["current"] > 0
        assert s["on_hold"]["count"] == 4 and s["on_hold"]["old"] > 0


def test_samples_are_real_runs_that_open_like_any_invoice(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import api, db
    monkeypatch.setattr(api, "store", db.Store(tmp_path / "ap.db"))
    monkeypatch.setattr(api, "SAMPLE_PDFS", tmp_path / "samples")
    with api.lock:
        results = api.load_samples()
    assert results and all(expected == actual for expected, actual in results.values())   # the pipeline decided
    c = TestClient(api.app)
    docs = [d for d in c.get("/api/documents").json() if d["source"] == "sample"]
    assert len(docs) == 9 and all(d["run_id"] for d in docs)
    run = c.get(f"/api/runs/{docs[0]['run_id']}").json()
    stages = [s["stage"] for s in run["documents"][0]["stages"]]
    assert {"validation", "vendor", "po_match", "decision"} <= set(stages)
    assert c.get(f"/api/runs/{docs[0]['run_id']}/pdf").headers["content-type"] == "application/pdf"
    hidden = next(d for d in docs if d["invoice_number"] == "KWS-2026-0097")
    assert hidden["security_hold"]                         # found by the real hidden-text scan of the PDF
