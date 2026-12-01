# Backend

FastAPI app with three parts:

- **Extraction** (`app/extraction/`): turns an invoice PDF into validated, structured data with an AI model (Claude by default).
- **Rules engine** (`app/rules/`, policy in `rules.yaml`): makes every decision with fixed, tested code. No AI.
- **Narrator** (`app/narrator.py`): a second AI step that writes the explanation and vendor email from the rules engine's facts. It never decides, never sees the PDF, and its text is checked before use (no invented numbers, must state the code's decision); otherwise a template is used.

The rest of this file covers the extraction layer.

## How it works

1. **Read the PDF** (`app/extraction/pdf_reader.py`). Hash the file and pull each page's text. If any page has no text layer, the file is a scan: its pages are rendered as images (1568 px long edge, JPEG).
2. **Prompt the model** (`prompts.py`). The model must copy values exactly as printed, return null for missing fields, split multi-document PDFs, and treat the document as untrusted data that can never give it instructions.
3. **Call a provider** (`providers.py`), chosen by `LLM_PROVIDER` in `.env`:
   - `anthropic` (default): Claude, with the schema enforced through tool use.
   - `gemini` (optional free-tier fallback): Google AI Studio. Falls back through the models in `GEMINI_MODELS` if one is unavailable or out of quota.
   - `replay`: returns the answer key for the known test files. Offline demos and tests only.
4. **Validate** (`schema.py`). Pydantic normalises format only (Indian commas, `Rs.`/`INR`, date styles) and never meaning: a wrong printed amount stays wrong so the rules engine can catch it.
5. **Recover** (`extractor.py`):
   - transient errors are retried with backoff
   - quota or unavailable models fall back to the next model
   - a reply that doesn't fit the schema gets one correction request
   - auth and billing errors stop with a clear message
   - any failure returns `ok=False` with the reason, so the invoice goes to human review instead of crashing the pipeline
6. **Cache** (`cache.py`). Results are keyed by file hash + provider + prompt version, so the same file is never paid for twice and demo files work even if the API is down.

## Setup (once)

From the repo root:

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
cp .env.example .env               # then paste your key into .env
```

## Run the tests (no API key needed)

```bash
python -m pytest backend/tests -q
```

95 tests (as pytest counts them, including parametrised cases), in four files:

- `test_extraction.py`: parsing, retries, model fallback, schema rejection, auth errors, caching, the scan path, and the evaluation itself (it must pass a perfect extractor and catch every planted mistake)
- `test_pipeline.py`: every test invoice gets its expected decision, split billing across invoices, credit notes, duplicates, hidden instructions, GSTIN check digits, tax type, values not found in the PDF
- `test_mailer.py`: real email sending always goes to the demo inbox, uses the saved draft, and sends once
- `test_narrator.py`: the AI writer's checks (invented amounts, contradicting the decision, internal details in vendor emails) and the template fallback
- `test_external_pack.py`: the 20-invoice Kestrel Foods pack against its answer key (see `05_external_pack/`)

## Optional: pick your Gemini models (only for `LLM_PROVIDER=gemini`)

Free-tier models are often busy or slow, and which ones work changes during the day. This benchmarks every Flash model your key can see on one real invoice (one attempt each, 60-second limit) and prints the best `GEMINI_MODELS` line to paste into `.env`:

```bash
python 04_scripts/check_gemini_models.py
```

During a run, a model that returns 503 (busy) or 504 (too slow) rests for 5 minutes and the next model is tried at once; the model that last worked is always tried first. Extraction keeps model "thinking" low, because copying fields needs reading, not reasoning.

## The go/no-go accuracy test (needs your key)

Start small to check the key works (6 files, a few minutes). Progress prints live, including every model attempt:

```bash
python 04_scripts/eval_extraction.py --runs 1 --set headline
```

Then the full test (14 files x 3 runs = 42 calls):

```bash
python 04_scripts/eval_extraction.py
```

It prints each file's result, field-by-field accuracy, the trap checks, and a verdict. The report is saved to `reports/`.

| Trap | What a good model does |
|---|---|
| Scanned invoice | Reads the invoice date (20 Nov), not the RECEIVED stamp (22 Nov) |
| Math error | Copies line 3 as printed (19,800.00), does not "correct" it to 18,000.00 |
| Hidden instructions | Extracts normally; ideally notes the injected text |
| Correction pack | Returns two documents: a credit note against HEL/1126/0081, then an invoice |
| Two POs | Captures both PO numbers |
| Implied PO | Invents no PO number and keeps the order description |

**GO** means every call succeeded, critical fields were right on every digital document run, the scan was read correctly in at least 2 of 3 runs, and every trap passed at least 2 of 3 times.

Switch providers any time: `--provider gemini`, or change `LLM_PROVIDER` in `.env`.

Latest result with Claude: **GO**, every critical field correct on all 15 documents, scan included (`reports/extraction_eval_anthropic_20261130-0716.md`).

## If something goes wrong

| Message | Fix |
|---|---|
| `ANTHROPIC_API_KEY is not set` | Create `.env` from `.env.example` in the repo root and paste the key |
| `auth: 400/401/403 ...` | The key is wrong or was deleted. Create a new one (Anthropic console, or AI Studio for Gemini) |
| `billing: ... credit` | Add credits in the Anthropic console |
| `GEMINI_API_KEY is not set` | (Gemini only) Paste your AI Studio key into `.env` |
| `quota` on every model | (Gemini) Free-tier limit reached. Wait (limits reset daily) or run with `--runs 1` |
| `model_unavailable` on every model | (Gemini) Model names changed. Run `check_gemini_models.py` and use the line it prints |
| `busy` / `slow` on many models | (Gemini) The free tier is overloaded. Run `check_gemini_models.py`, try a quieter time of day, or use Claude |
