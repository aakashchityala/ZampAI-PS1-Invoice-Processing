# Invoice Processing Agent (ZampAI PS-1)

An accounts-payable agent that takes an invoice PDF, digital or scanned, and decides whether to **approve**, **hold for review**, **reject**, or **apply it as a credit**. It shows every step and the evidence behind the decision, and drafts the email to the vendor when something needs fixing.

**Live demo:** _add the Render link here_

## The core idea: AI reads, rules decide

```
PDF ─▶ security scan ─▶ AI extraction ─▶ validation ─▶ rules engine ─▶ decision ─▶ AI explanation + vendor email
       (hidden text,     (Claude, copies    (format only,   (vendor master,     (fixed       (checked: no invented
        injection)        values as printed) never meaning)  history, POs, tax)  code)        numbers, never decides)
```

- **The AI never makes the decision.** Claude only reads the invoice into structured fields. Approve, hold or reject comes from deterministic, tested rules, so every decision can be reproduced and audited.
- **The invoice is treated as untrusted.** Hidden text and instructions aimed at automated systems are detected and flagged. The second AI step, which writes the explanation, never sees the PDF.
- **Failures go to a person, not a crash.** If extraction fails or a value can't be found in the PDF, the invoice is held for human review with the reason.
- **Policy is configuration.** Tolerances, date limits and severities live in `rules.yaml`; another client's policy is another file.

Architecture diagram: [`01_docs/PS1_architecture.png`](01_docs/PS1_architecture.png).

## Results

| Test | Result |
|---|---|
| **Independent QC pack**: 20 invalid invoices from a third party, with its own buyer (Kestrel Foods), vendors, POs, policy and answer key. Only the data and policy file changed, not the code. | **19 / 20** match the answer key. [Report](reports/external_pack_anthropic_20261201-0210.md) |
| **Extraction accuracy** on the 15 test documents (Claude Sonnet) | **GO**: every critical field correct on all 15, scan included. [Report](reports/extraction_eval_anthropic_20261130-0716.md) (run before the test invoices were re-issued to Kestrel; rerun with `python 04_scripts/eval_extraction.py`) |
| **Automated tests** | 95 passing, no API key needed: `python -m pytest backend/tests -q` |

**Known gap:** the one miss (INV_20) is a 3-way match: billed quantity is above the quantity received on the goods receipt note. Goods receipts aren't modelled yet; that is the next thing to build.

## What it checks

About 45 reason codes, each with evidence, grouped as:

- **Vendor**: unknown or blocked vendor, GSTIN invalid or not matching the vendor master, bank account changed, impersonation (known name, new GSTIN)
- **Duplicates**: exact duplicate, near-duplicate or re-issued number, same file uploaded twice
- **Purchase order**: PO missing, closed, ambiguous, belonging to another vendor, or inferred from the description; price variance; quantity over PO; lines not on the PO; cumulative billing over the PO balance; one invoice across two POs
- **Tax and arithmetic**: line and total maths, wrong GST rate, CGST/SGST vs IGST, tax-inclusive pricing
- **Dates**: future-dated, stale, dated before the PO
- **Documents**: missing fields, wrong bill-to entity, credit notes linked to the invoice they correct, several documents in one PDF
- **Security**: hidden text, prompt injection, values the AI returned that are not in the PDF

## Run it locally

Needs Python 3.12+ and Node 20+.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env                       # paste your ANTHROPIC_API_KEY
(cd frontend && npm install && npm run build)
python -m uvicorn app.api:app --app-dir backend --port 8000
```

Open http://localhost:8000. With no key, set `LLM_PROVIDER=replay` in `.env` to run the test invoices offline from the answer key.

The app works for one buyer, **Kestrel Foods Pvt Ltd** (Bengaluru). Its single vendor master holds the vendors and POs for both the test invoices in `03_test_invoices/` and the 20-invoice QC pack, so the same server runs all of them. For the QC pack's date checks to match its answer key, start the server with `PROCESSING_DATE=2026-11-30` and upload `05_external_pack/invoices/INV_01` to `INV_20` in order. To score the whole pack from the command line: `python 04_scripts/run_external_pack.py`.

**With Docker:** `docker build -t invoice-agent . && docker run -p 8000:8000 --env-file .env invoice-agent`

## Vendor emails

When an invoice is held or rejected for something the vendor must fix, the app drafts an email to the address in the vendor master (never one printed on the invoice). The test vendors use reserved `.example` addresses, so nothing can reach a real company.

To send for real in a demo, set `EMAIL_DELIVER_TO` plus either `RESEND_API_KEY` or Gmail SMTP settings (see `.env.example`). **Send email** then delivers the draft to that one inbox, with the vendor's address noted at the top. A person has to click Send; each draft can be sent once; the text comes from the saved decision, so the public link can't be used to send anything else.

## Deploy

The `Dockerfile` builds the UI and serves the UI and API from one URL on `$PORT`, so it runs on Render, Railway or Fly.io as a Docker web service. Set `ANTHROPIC_API_KEY` and `PROCESSING_DATE=2026-11-30` in the platform's environment settings, and `/api/health` as the health check. The database is SQLite and starts fresh on each deploy.

## Repository

| Path | What's in it |
|---|---|
| `backend/` | FastAPI app: extraction, rules engine, narrator, API, tests. See [`backend/README.md`](backend/README.md) |
| `frontend/` | React + Tailwind UI: upload, live run view, dashboard, purchase orders |
| `01_docs/` | Problem statement, edge-case analysis, architecture, build roadmap |
| `02_test_data/` | Kestrel's master data: vendors, POs, invoice history (written by `04_scripts/seed_data.py`, which merges in the QC pack's data) |
| `03_test_invoices/` | 14 test PDFs (15 documents) billed to Kestrel, with expected extractions and outcomes. See [`03_test_invoices/README.md`](03_test_invoices/README.md) |
| `04_scripts/` | Generate and verify test data, run the pipeline, evaluate extraction, score the QC pack |
| `05_external_pack/` | The independent Kestrel Foods QC pack. See [`05_external_pack/README.md`](05_external_pack/README.md) |
| `reports/` | Saved evaluation reports |

## Not production-ready yet

This is a working prototype. Before real use it would need: login and roles (today anyone with the link can upload or reset), maker-checker approval and an audit log per user, a job queue and Postgres instead of one process and SQLite, ERP integration for master data and posting, and goods-receipt (3-way) matching.
