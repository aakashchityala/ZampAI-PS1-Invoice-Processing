"""Optional: only needed if you run extraction on the Gemini free tier (LLM_PROVIDER=gemini) instead of
the default, Claude.

Benchmark every Gemini Flash model your key can see on one real invoice, then recommend the
order to put in GEMINI_MODELS in your .env.

    python 04_scripts/check_gemini_models.py               # the happy-path invoice
    python 04_scripts/check_gemini_models.py --scan        # the scanned invoice (vision path)

Each model gets one attempt with a 60-second limit. Results print as they arrive.
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "04_scripts"))

from app.config import get_settings  # noqa: E402
from app.extraction.extractor import extract  # noqa: E402
from app.extraction.providers import GeminiProvider, ProviderError  # noqa: E402
from eval_extraction import CRITICAL, compare  # noqa: E402

SKIP = ("tts", "live", "image", "audio", "transcribe", "embedding", "robotics")

ap = argparse.ArgumentParser()
ap.add_argument("--scan", action="store_true", help="benchmark on the scanned invoice instead")
args = ap.parse_args()
fname = "headline/02_scanned_evergreen.pdf" if args.scan else "headline/01_happy_path_greenleaf.pdf"
key = json.loads((ROOT / "03_test_invoices" / "expected_extractions.json").read_text())[fname]

s = get_settings()
s.request_timeout_s = 60
try:
    probe = GeminiProvider(s.gemini_api_key, [], timeout_s=60)
except ProviderError as e:
    sys.exit(f"Cannot start: {e}")

try:
    visible = sorted(m.name.replace("models/", "") for m in probe._client.models.list())
    models = [m for m in visible if "flash" in m and not any(x in m for x in SKIP)]
except Exception as e:
    print(f"(could not list models: {type(e).__name__}; using GEMINI_MODELS from .env)")
    models = list(s.gemini_models)

print(f"Benchmarking {len(models)} model(s) on {fname}, one attempt each, 60s limit.\n", flush=True)
results = []
for m in models:
    print(f"  {m:28s} ...", end="", flush=True)
    provider = GeminiProvider(s.gemini_api_key, [m], timeout_s=60)
    out = extract(ROOT / "03_test_invoices" / fname, provider=provider, settings=s, use_cache=False,
                  sleep=lambda x: None)
    if out.ok:
        docs = [d.model_dump() for d in out.result.documents]
        cmp = compare(key, docs)
        crit_ok = all(cmp[0][f][0] for f in CRITICAL)
        all_ok = all(v[0] for doc in cmp for v in doc.values())
        verdict = "all fields correct" if all_ok else ("critical fields correct" if crit_ok else "WRONG FIELDS")
        results.append((m, out.seconds, crit_ok))
        print(f"\r  OK    {m:28s} {out.seconds:5.1f}s  {verdict}", flush=True)
    else:
        print(f"\r  FAIL  {m:28s} {out.seconds:5.1f}s  {out.error[:110]}", flush=True)

good = [m for m, t, ok in sorted(results, key=lambda r: r[1]) if ok]
if good:
    rest = [m for m in models if m not in good]
    print("\nRecommended line for your .env (correct models, fastest first, others as backup):\n")
    print("GEMINI_MODELS=" + ",".join(good + rest))
else:
    print("\nNo model answered correctly within 60s. The free tier may be overloaded: try again later,"
          " or use LLM_PROVIDER=anthropic.")
