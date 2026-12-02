"""SQLite store: master data (vendors, POs), invoice history, and every pipeline run.

PO balances are never stored; they are computed from allocations of invoices whose status
consumes budget (APPROVED, PAID). One source of truth, so balances cannot drift.
"""
import csv
import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from .config import REPO_ROOT

# Master data to seed from: DATA_DIR (absolute, or relative to the repo root), default 02_test_data.
DATA_DIR = Path(os.getenv("DATA_DIR") or "02_test_data")
DATA_DIR = DATA_DIR if DATA_DIR.is_absolute() else REPO_ROOT / DATA_DIR
DEFAULT_DB = Path(os.getenv("DB_PATH", REPO_ROOT / ".data" / "ap.db"))

CONSUMING = ("APPROVED", "PAID")                  # statuses that use up PO budget
ACTIVE = ("APPROVED", "PAID", "ON_HOLD", "NEEDS_REVIEW")   # statuses a duplicate is checked against

SCHEMA = """
CREATE TABLE IF NOT EXISTS buyer (gstin TEXT PRIMARY KEY, name TEXT, address TEXT, state TEXT, state_code TEXT);
CREATE TABLE IF NOT EXISTS vendors (
  vendor_id TEXT PRIMARY KEY, legal_name TEXT, gstin TEXT UNIQUE, pan TEXT, state TEXT, state_code TEXT,
  city TEXT, address TEXT, status TEXT, status_reason TEXT, payment_terms_days INTEGER, contact_phone TEXT,
  bank_name TEXT, account_number TEXT, ifsc TEXT, remit_email TEXT);
CREATE TABLE IF NOT EXISTS purchase_orders (
  po_number TEXT PRIMARY KEY, vendor_id TEXT, po_date TEXT, department TEXT, description TEXT, currency TEXT,
  tax_rate_pct REAL, subtotal REAL, tax_amount REAL, total REAL, status TEXT);
CREATE TABLE IF NOT EXISTS po_lines (
  po_number TEXT, line_no INTEGER, item_code TEXT, description TEXT, hsn_sac TEXT, qty REAL, uom TEXT,
  unit_price REAL, line_amount REAL, PRIMARY KEY (po_number, line_no));
CREATE TABLE IF NOT EXISTS invoices (
  invoice_id INTEGER PRIMARY KEY AUTOINCREMENT, vendor_id TEXT, document_type TEXT, invoice_number TEXT,
  invoice_date TEXT, po_numbers TEXT, subtotal REAL, tax_amount REAL, total REAL, status TEXT,
  status_reason TEXT, referenced_invoice TEXT, source TEXT, run_id TEXT, doc_index INTEGER,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS allocations (invoice_id INTEGER, po_number TEXT, amount REAL);
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, file_name TEXT, sha256 TEXT, started_at TEXT, finished_at TEXT, status TEXT,
  mode TEXT, provider TEXT, model TEXT, seconds REAL, summary TEXT, result_json TEXT);
CREATE TABLE IF NOT EXISTS run_stages (
  run_id TEXT, doc_index INTEGER, seq INTEGER, stage TEXT, status TEXT, summary TEXT, findings_json TEXT,
  data_json TEXT, ms INTEGER);
CREATE TABLE IF NOT EXISTS reviews (
  invoice_id INTEGER, action TEXT, note TEXT, reviewer TEXT, previous_status TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS vendor_changes (
  vendor_id TEXT, field TEXT, old_value TEXT, new_value TEXT, note TEXT, changed_by TEXT,
  changed_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS po_changes (
  po_number TEXT, action TEXT, note TEXT, changed_by TEXT, changed_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS vendor_emails (
  run_id TEXT, doc_index INTEGER, to_address TEXT, subject TEXT, sent_at TEXT DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (run_id, doc_index));
CREATE INDEX IF NOT EXISTS ix_inv_vendor ON invoices(vendor_id);
CREATE INDEX IF NOT EXISTS ix_alloc_po ON allocations(po_number);
CREATE INDEX IF NOT EXISTS ix_runs_sha ON runs(sha256);
"""


def _rows(name, data_dir=None):
    with open(Path(data_dir or DATA_DIR) / name, newline="") as f:
        return list(csv.DictReader(f))


def _num(v):
    return float(v) if v not in (None, "") else None


class Store:
    """Thin wrapper over one SQLite file. Safe to share across threads (one lock around writes)."""

    def __init__(self, path=DEFAULT_DB, data_dir=None):
        self.path = Path(path)
        self.data_dir = Path(data_dir) if data_dir else DATA_DIR
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        if not self.conn.execute("SELECT 1 FROM vendors LIMIT 1").fetchone():
            self.seed()

    @contextmanager
    def tx(self):
        with self._lock:
            try:
                yield self.conn
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise

    # ------------------------------------------------------------------ seeding

    def seed(self):
        """Load master data and invoice history from the data folder (a clean, known demo state)."""
        with self.tx() as c:
            for t in ("buyer", "vendors", "purchase_orders", "po_lines", "invoices", "allocations", "runs",
                      "run_stages", "reviews", "vendor_emails", "vendor_changes", "po_changes"):
                c.execute(f"DELETE FROM {t}")
            b = _rows("buyer.csv", self.data_dir)[0]
            c.execute("INSERT INTO buyer VALUES (?,?,?,?,?)", (b["gstin"], b["name"], b["address"], b["state"],
                                                               b["state_code"]))
            for v in _rows("vendors.csv", self.data_dir):
                c.execute("INSERT INTO vendors VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                    v["vendor_id"], v["legal_name"], v["gstin"], v["pan"], v["state"], v["state_code"], v["city"],
                    v["address"], v["status"], v["status_reason"], int(v["payment_terms_days"]),
                    v.get("contact_phone", ""), v["bank_name"], v["account_number"], v["ifsc"], v["remit_email"]))
            for p in _rows("purchase_orders.csv", self.data_dir):
                c.execute("INSERT INTO purchase_orders VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                    p["po_number"], p["vendor_id"], p["po_date"], p["department"], p["description"], p["currency"],
                    _num(p["tax_rate_pct"]), _num(p["subtotal"]), _num(p["tax_amount"]), _num(p["total"]),
                    p["status"]))
            for l in _rows("po_lines.csv", self.data_dir):
                c.execute("INSERT INTO po_lines VALUES (?,?,?,?,?,?,?,?,?)", (
                    l["po_number"], int(l["line_no"]), l["item_code"], l["description"], l["hsn_sac"],
                    _num(l["qty"]), l["uom"], _num(l["unit_price"]), _num(l["line_amount"])))
            for h in _rows("invoice_history.csv", self.data_dir):
                cur = c.execute(
                    "INSERT INTO invoices (vendor_id, document_type, invoice_number, invoice_date, po_numbers, "
                    "subtotal, tax_amount, total, status, status_reason, source, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,COALESCE(?, CURRENT_TIMESTAMP))",
                    (h["vendor_id"], "invoice", h["invoice_number"], h["invoice_date"], h["po_number"],
                     _num(h["subtotal"]), _num(h["tax_amount"]), _num(h["total"]), h["status"],
                     h.get("hold_reason", ""), "history", h.get("processed_on") or None))
                c.execute("INSERT INTO allocations VALUES (?,?,?)", (cur.lastrowid, h["po_number"], _num(h["total"])))
            self._seed_samples(c)

    def _seed_samples(self, c):
        """Vendors and POs of the sample invoices (02_test_data/sample). The invoices themselves are run through
        the pipeline by samples.load after every reset, so they open like any processed invoice."""
        folder = self.data_dir / "sample"
        if not (folder / "invoices.csv").exists():
            return
        from datetime import timedelta

        from .rules.config import processing_date
        ago = lambda days: (processing_date() - timedelta(days=int(days))).isoformat()  # noqa: E731
        for v in _rows("vendors.csv", folder):
            c.execute("INSERT INTO vendors VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                v["vendor_id"], v["legal_name"], v["gstin"], v["pan"], v["state"], v["state_code"], v["city"],
                v["address"], v["status"], v["status_reason"], int(v["payment_terms_days"]), v["contact_phone"],
                v["bank_name"], v["account_number"], v["ifsc"], v["remit_email"]))
        for p in _rows("purchase_orders.csv", folder):
            c.execute("INSERT INTO purchase_orders VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                p["po_number"], p["vendor_id"], ago(p["po_days_ago"]), p["department"], p["description"],
                p["currency"], _num(p["tax_rate_pct"]), _num(p["subtotal"]), _num(p["tax_amount"]), _num(p["total"]),
                p["status"]))
        for l in _rows("po_lines.csv", folder):
            c.execute("INSERT INTO po_lines VALUES (?,?,?,?,?,?,?,?,?)", (
                l["po_number"], int(l["line_no"]), l["item_code"], l["description"], l["hsn_sac"], _num(l["qty"]),
                l["uom"], _num(l["unit_price"]), _num(l["line_amount"])))

    def reset(self):
        self.seed()

    # ------------------------------------------------------------------ reads

    def buyer(self):
        return dict(self.conn.execute("SELECT * FROM buyer").fetchone())

    def vendors(self):
        return [dict(r) for r in self.conn.execute("SELECT * FROM vendors")]

    def add_vendor(self, c, v):
        c.execute("INSERT INTO vendors VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
            v["vendor_id"], v["legal_name"], v["gstin"], v["pan"], v["state"], v["state_code"], v["city"],
            v["address"], v["status"], v["status_reason"], v["payment_terms_days"], v["contact_phone"],
            v["bank_name"], v["account_number"], v["ifsc"], v["remit_email"]))

    def add_po(self, c, po, lines):
        c.execute("INSERT INTO purchase_orders VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
            po["po_number"], po["vendor_id"], po["po_date"], po["department"], po["description"], po["currency"],
            po["tax_rate_pct"], po["subtotal"], po["tax_amount"], po["total"], po["status"]))
        for l in lines:
            c.execute("INSERT INTO po_lines VALUES (?,?,?,?,?,?,?,?,?)", (
                po["po_number"], l["line_no"], l["item_code"], l["description"], l["hsn_sac"], l["qty"], l["uom"],
                l["unit_price"], l["line_amount"]))

    def update_vendor(self, c, v, changes, note, by):
        c.execute("UPDATE vendors SET legal_name=?, address=?, city=?, payment_terms_days=?, contact_phone=?, "
                  "remit_email=?, bank_name=?, account_number=?, ifsc=?, status=?, status_reason=? WHERE vendor_id=?",
                  (v["legal_name"], v["address"], v["city"], v["payment_terms_days"], v["contact_phone"],
                   v["remit_email"], v["bank_name"], v["account_number"], v["ifsc"], v["status"], v["status_reason"],
                   v["vendor_id"]))
        for field, old, new in changes:
            c.execute("INSERT INTO vendor_changes (vendor_id, field, old_value, new_value, note, changed_by) "
                      "VALUES (?,?,?,?,?,?)", (v["vendor_id"], field, "" if old is None else str(old), str(new), note, by))

    def vendor_usage(self, vendor_id):
        q = lambda t: self.conn.execute(f"SELECT COUNT(*) FROM {t} WHERE vendor_id=?", (vendor_id,)).fetchone()[0]  # noqa: E731
        return {"invoices": q("invoices"), "pos": q("purchase_orders")}

    def vendor_changes(self, vendor_id):
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM vendor_changes WHERE vendor_id=? ORDER BY rowid DESC", (vendor_id,))]

    def vendor(self, vendor_id):
        r = self.conn.execute("SELECT * FROM vendors WHERE vendor_id=?", (vendor_id,)).fetchone()
        return dict(r) if r else None

    def po(self, po_number):
        r = self.conn.execute("SELECT * FROM purchase_orders WHERE upper(po_number)=upper(?)", (po_number,)).fetchone()
        if not r:
            return None
        po = dict(r)
        po["lines"] = [dict(l) for l in self.conn.execute(
            "SELECT * FROM po_lines WHERE po_number=? ORDER BY line_no", (po["po_number"],))]
        po["consumed"] = self.consumed(po["po_number"])
        po["remaining"] = round(po["total"] - po["consumed"], 2)
        return po

    def open_pos_for_vendor(self, vendor_id):
        nums = [r[0] for r in self.conn.execute(
            "SELECT po_number FROM purchase_orders WHERE vendor_id=? AND status='OPEN' ORDER BY po_number", (vendor_id,))]
        return [self.po(n) for n in nums]

    def consumed(self, po_number):
        q = ("SELECT COALESCE(SUM(a.amount),0) FROM allocations a JOIN invoices i ON i.invoice_id=a.invoice_id "
             f"WHERE a.po_number=? AND i.status IN ({','.join('?' * len(CONSUMING))})")
        return round(self.conn.execute(q, (po_number, *CONSUMING)).fetchone()[0], 2)

    def vendor_documents(self, vendor_id, statuses=ACTIVE, document_type=None):
        q = (f"SELECT * FROM invoices WHERE vendor_id=? AND status IN ({','.join('?' * len(statuses))})")
        args = [vendor_id, *statuses]
        if document_type:
            q += " AND document_type=?"
            args.append(document_type)
        return [dict(r) for r in self.conn.execute(q, args)]

    def find_invoice(self, vendor_id, invoice_number):
        r = self.conn.execute(
            "SELECT * FROM invoices WHERE vendor_id=? AND document_type='invoice' AND "
            "upper(replace(invoice_number,' ',''))=upper(replace(?,' ','')) ORDER BY invoice_id DESC LIMIT 1",
            (vendor_id, invoice_number)).fetchone()
        return dict(r) if r else None

    def run_by_sha(self, sha256):
        r = self.conn.execute("SELECT * FROM runs WHERE sha256=? AND status='completed' ORDER BY started_at DESC "
                              "LIMIT 1", (sha256,)).fetchone()
        return dict(r) if r else None

    def runs(self, limit=200):
        return [dict(r) for r in self.conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,))]

    def run(self, run_id):
        r = self.conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        return dict(r) if r else None

    def documents(self, limit=500):
        """Every invoice and credit note on file (seeded history and processed), newest first, for the dashboard."""
        rows = self.conn.execute(
            "SELECT i.*, v.legal_name AS vendor_name, v.payment_terms_days, v.status AS vendor_status, "
            "v.status_reason AS vendor_status_reason, r.file_name, "
            "COALESCE(json_extract(r.summary, '$.security_hold'), i.source = 'sample' AND "
            "(i.status_reason LIKE '%HIDDEN_TEXT%' OR i.status_reason LIKE '%PROMPT_INJECTION%')) AS security_hold, e.sent_at AS email_sent_at, "
            "(SELECT action FROM reviews WHERE invoice_id=i.invoice_id ORDER BY rowid DESC LIMIT 1) AS review_action, "
            "(SELECT note FROM reviews WHERE invoice_id=i.invoice_id ORDER BY rowid DESC LIMIT 1) AS review_note "
            "FROM invoices i LEFT JOIN vendors v ON v.vendor_id=i.vendor_id LEFT JOIN runs r ON r.run_id=i.run_id "
            "LEFT JOIN vendor_emails e ON e.run_id=i.run_id AND e.doc_index=i.doc_index "
            "ORDER BY i.invoice_id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    def invoice(self, invoice_id):
        r = self.conn.execute("SELECT * FROM invoices WHERE invoice_id=?", (invoice_id,)).fetchone()
        return dict(r) if r else None

    def all_pos(self):
        nums = [r[0] for r in self.conn.execute("SELECT po_number FROM purchase_orders ORDER BY po_number")]
        out = []
        for n in nums:
            p = self.po(n)
            p["vendor_name"] = (self.vendor(p["vendor_id"]) or {}).get("legal_name")
            last = self.conn.execute("SELECT action, note, changed_at FROM po_changes WHERE po_number=? "
                                     "ORDER BY rowid DESC LIMIT 1", (n,)).fetchone()
            p["last_change"] = dict(last) if last else None
            p["invoice_count"] = self.po_usage(n)
            out.append(p)
        return out

    def review(self, c, invoice_id, action, note, reviewer, previous_status):
        c.execute("INSERT INTO reviews (invoice_id, action, note, reviewer, previous_status) VALUES (?,?,?,?,?)",
                  (invoice_id, action, note, reviewer, previous_status))

    def email_sent_at(self, run_id, doc_index):
        r = self.conn.execute("SELECT sent_at FROM vendor_emails WHERE run_id=? AND doc_index=?",
                              (run_id, doc_index)).fetchone()
        return r[0] if r else None

    def mark_email_sent(self, c, run_id, doc_index, to_address, subject):
        c.execute("INSERT OR REPLACE INTO vendor_emails (run_id, doc_index, to_address, subject) VALUES (?,?,?,?)",
                  (run_id, doc_index, to_address, subject))

    # ------------------------------------------------------------------ writes

    def record_document(self, c, vendor_id, doc, status, reason, run_id, doc_index, allocations):
        cur = c.execute(
            "INSERT INTO invoices (vendor_id, document_type, invoice_number, invoice_date, po_numbers, subtotal, "
            "tax_amount, total, status, status_reason, referenced_invoice, source, run_id, doc_index) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (vendor_id, doc.document_type, doc.invoice_number, doc.invoice_date,
             ";".join(sorted(allocations)) or ";".join(doc.po_references), doc.subtotal,
             round(sum(t.amount for t in doc.tax_lines), 2), doc.total, status, reason, doc.referenced_invoice,
             "pipeline", run_id, doc_index))
        for po_number, amount in allocations.items():
            c.execute("INSERT INTO allocations VALUES (?,?,?)", (cur.lastrowid, po_number, round(amount, 2)))
        if status in CONSUMING:
            self.auto_close(c, allocations)
        return cur.lastrowid

    def set_invoice_status(self, c, invoice_id, status, reason):
        c.execute("UPDATE invoices SET status=?, status_reason=? WHERE invoice_id=?", (status, reason, invoice_id))
        pos = [r[0] for r in c.execute("SELECT po_number FROM allocations WHERE invoice_id=?", (invoice_id,))]
        if status in CONSUMING:
            self.auto_close(c, pos)
        else:                                     # budget released (an approval put on hold or rejected)
            self.auto_reopen(c, pos)

    # ------------------------------------------------------------------ PO lifecycle

    def auto_close(self, c, po_numbers):
        """A PO whose budget an approval has used up is closed, as an ERP would: nothing more can be billed to it.
        Only on a new approval; seeded data is left as loaded."""
        for n in set(po_numbers):
            p = self.po(n)
            if p and p["status"] == "OPEN" and p["remaining"] <= 0.5:
                c.execute("UPDATE purchase_orders SET status='CLOSED' WHERE po_number=?", (n,))
                self.log_po(c, n, "auto_close", "Fully billed", "system")

    def auto_reopen(self, c, po_numbers):
        """Undo an auto-close when the approval that used up the budget is taken back. A PO closed by a person
        stays closed."""
        for n in set(po_numbers):
            p = self.po(n)
            last = c.execute("SELECT action FROM po_changes WHERE po_number=? ORDER BY rowid DESC LIMIT 1",
                             (n,)).fetchone()
            if p and p["status"] == "CLOSED" and last and last[0] == "auto_close" and p["remaining"] > 0.5:
                c.execute("UPDATE purchase_orders SET status='OPEN' WHERE po_number=?", (n,))
                self.log_po(c, n, "auto_reopen", "An approval against it was taken back", "system")

    def set_po_status(self, c, po_number, status, note, by):
        c.execute("UPDATE purchase_orders SET status=? WHERE po_number=?", (status, po_number))
        self.log_po(c, po_number, "close" if status == "CLOSED" else "reopen", note, by)

    def log_po(self, c, po_number, action, note, by):
        c.execute("INSERT INTO po_changes (po_number, action, note, changed_by) VALUES (?,?,?,?)",
                  (po_number, action, note, by))

    def po_usage(self, po_number):
        """Invoices of any status that use or quote this PO (rejected and held ones too)."""
        return self.conn.execute(
            "SELECT COUNT(DISTINCT i.invoice_id) FROM invoices i LEFT JOIN allocations a ON a.invoice_id=i.invoice_id "
            "WHERE upper(a.po_number)=upper(?) OR (';' || upper(i.po_numbers) || ';') LIKE '%;' || upper(?) || ';%'",
            (po_number, po_number)).fetchone()[0]

    def replace_po(self, c, po, lines):
        c.execute("UPDATE purchase_orders SET vendor_id=?, po_date=?, department=?, description=?, tax_rate_pct=?, "
                  "subtotal=?, tax_amount=?, total=? WHERE po_number=?",
                  (po["vendor_id"], po["po_date"], po["department"], po["description"], po["tax_rate_pct"],
                   po["subtotal"], po["tax_amount"], po["total"], po["po_number"]))
        c.execute("DELETE FROM po_lines WHERE po_number=?", (po["po_number"],))
        for l in lines:
            c.execute("INSERT INTO po_lines VALUES (?,?,?,?,?,?,?,?,?)", (
                po["po_number"], l["line_no"], l["item_code"], l["description"], l["hsn_sac"], l["qty"], l["uom"],
                l["unit_price"], l["line_amount"]))

    def delete_po(self, c, po_number):
        c.execute("DELETE FROM po_lines WHERE po_number=?", (po_number,))
        c.execute("DELETE FROM purchase_orders WHERE po_number=?", (po_number,))
        c.execute("DELETE FROM po_changes WHERE po_number=?", (po_number,))

    def po_changes(self, po_number):
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM po_changes WHERE po_number=? ORDER BY rowid DESC", (po_number,))]

    def save_run(self, c, run):
        c.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
            run["run_id"], run["file_name"], run["sha256"], run["started_at"], run["finished_at"], run["status"],
            run.get("mode"), run.get("provider"), run.get("model"), run.get("seconds"),
            json.dumps(run.get("summary", {})), json.dumps(run, default=str)))
        c.execute("DELETE FROM run_stages WHERE run_id=?", (run["run_id"],))
        seq = 0
        for s in run.get("file_stages", []):
            seq += 1
            c.execute("INSERT INTO run_stages VALUES (?,?,?,?,?,?,?,?,?)", (
                run["run_id"], 0, seq, s["stage"], s["status"], s["summary"], json.dumps(s.get("findings", [])),
                json.dumps(s.get("data", {}), default=str), s.get("ms", 0)))
        for d in run.get("documents", []):
            for s in d["stages"]:
                seq += 1
                c.execute("INSERT INTO run_stages VALUES (?,?,?,?,?,?,?,?,?)", (
                    run["run_id"], d["doc_index"], seq, s["stage"], s["status"], s["summary"],
                    json.dumps(s.get("findings", [])), json.dumps(s.get("data", {}), default=str), s.get("ms", 0)))
