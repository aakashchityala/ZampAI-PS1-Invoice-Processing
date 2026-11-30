"""extract(): PDF in, validated ExtractionResult out, with a trace of every attempt.

Order of work:
  1. Read the PDF (hash, text layer, scan detection).
  2. Return the cached result if this exact file was already extracted with this provider and prompt.
  3. Call the provider; retry transient errors; fall back to the next model on quota or
     availability errors; if the reply does not fit the schema, ask once for a corrected reply.
  4. Validate with Pydantic. Anything that still fails comes back as ok=False with the reason,
     so the pipeline can route the invoice to human review instead of crashing.
"""
import json
import re
import time
from dataclasses import dataclass, field

from pydantic import ValidationError

from ..config import get_settings
from . import cache
from .pdf_reader import read_pdf
from .prompts import PROMPT_VERSION, SYSTEM_PROMPT, repair_prompt, user_prompt
from .providers import ProviderError, make_provider
from .schema import ExtractionResult, json_schema

TRANSIENT_RETRIES = 2
BACKOFF_S = (2, 5)
STOP_KINDS = {"auth", "billing", "bad_request"}
NEXT_MODEL_KINDS = {"busy", "slow", "quota", "model_unavailable"}
COOLDOWN_S = 300

# Shared across calls in one process: which model last worked, and which are resting after failing.
_last_good = {}
_resting_until = {}


def _model_order(provider):
    """Last model that worked first; resting models last (still tried if nothing else works)."""
    now = time.monotonic()
    models = list(provider.models)
    good = _last_good.get(provider.name)
    if good in models:
        models.remove(good)
        models.insert(0, good)
    fresh = [m for m in models if _resting_until.get((provider.name, m), 0) <= now]
    resting = [m for m in models if m not in fresh]
    return fresh + resting


def reset_model_memory():
    _last_good.clear()
    _resting_until.clear()


@dataclass
class ExtractionOutcome:
    ok: bool
    result: ExtractionResult = None
    error: str = None
    provider: str = None
    model: str = None
    mode: str = None
    sha256: str = None
    cached: bool = False
    seconds: float = 0.0
    usage: dict = field(default_factory=dict)
    events: list = field(default_factory=list)

    def summary(self):
        if not self.ok:
            return f"FAILED ({self.error})"
        n = len(self.result.documents)
        src = "cache" if self.cached else f"{self.provider}/{self.model}"
        return f"{n} document(s) via {self.mode} path from {src} in {self.seconds:.1f}s"


def parse_json(text):
    """Accept bare JSON, JSON in ```fences```, or JSON with chatter around it."""
    t = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if fence:
        t = fence.group(1).strip()
    if not t.startswith(("{", "[")):
        start, end = t.find("{"), t.rfind("}")
        if start == -1 or end == -1:
            raise ValueError("no JSON object in the reply")
        t = t[start:end + 1]
    data = json.loads(t)
    if isinstance(data, list):           # some models return the documents array alone
        data = {"documents": data}
    return data


def _validate(text):
    return ExtractionResult.model_validate(parse_json(text))


def extract(path, provider=None, settings=None, use_cache=True, source_name=None, sleep=time.sleep, on_event=None):
    settings = settings or get_settings()
    t0 = time.monotonic()
    pdf = read_pdf(path)
    out = ExtractionOutcome(ok=False, mode=pdf.mode, sha256=pdf.sha256)
    if on_event:
        out.events = _LiveEvents(on_event, t0)
    try:
        provider = provider or make_provider(settings)
    except ProviderError as e:
        out.error = str(e)
        return out
    out.provider = provider.name
    if hasattr(provider, "source_name"):
        provider.source_name = source_name

    key = cache.key_for(pdf.sha256, provider.name, PROMPT_VERSION)
    if use_cache:
        hit = cache.load(settings.cache_dir, key)
        if hit:
            out.ok, out.cached = True, True
            out.result = ExtractionResult.model_validate(hit["result"])
            out.model, out.usage = hit.get("model"), hit.get("usage", {})
            out.events.append("cache hit")
            out.seconds = time.monotonic() - t0
            return out

    schema = json_schema()
    if pdf.mode == "text":
        images, prompt = [], user_prompt(schema, document_text=pdf.text_with_page_markers())
    else:
        images = pdf.page_images()
        prompt = user_prompt(schema, page_count=len(images))

    last_error = "no model attempted"
    for model in _model_order(provider):
        attempt = 0
        while True:
            attempt += 1
            out.events.append(f"{model}: calling ({pdf.mode} path)")
            try:
                raw = provider.call(SYSTEM_PROMPT, prompt, images, schema, model)
            except ProviderError as e:
                last_error = f"{model}: {e.kind}: {_short(e)}"
                out.events.append(last_error)
                if e.kind in ("busy", "slow"):
                    _resting_until[(provider.name, model)] = time.monotonic() + COOLDOWN_S
                    out.events.append(f"{model}: resting for {COOLDOWN_S // 60} min; trying the next model")
                    break
                if e.kind == "transient" and attempt <= TRANSIENT_RETRIES:
                    sleep(BACKOFF_S[min(attempt - 1, len(BACKOFF_S) - 1)])
                    continue
                if e.kind == "schema_rejected" and provider.send_schema:
                    provider.send_schema = False      # the schema is also in the prompt text
                    out.events.append(f"{model}: retrying with the schema in the prompt only")
                    continue
                if e.kind in STOP_KINDS:
                    out.error = last_error
                    out.seconds = time.monotonic() - t0
                    return out
                break                                  # quota / unavailable / retries spent: next model
            except Exception as e:                     # a bug or SDK change must not crash the pipeline
                out.error = f"{model}: unexpected {type(e).__name__}: {_short(e)}"
                out.events.append(out.error)
                out.seconds = time.monotonic() - t0
                return out
            try:
                result = _validate(raw.text)
            except (ValueError, ValidationError) as ve:
                out.events.append(f"{model}: reply did not fit the schema; asking once for a correction")
                try:
                    fixed = provider.call(SYSTEM_PROMPT, repair_prompt(raw.text, _short(ve)), [], schema, model)
                    result = _validate(fixed.text)
                    raw = _merge_usage(raw, fixed)
                except (ProviderError, ValueError, ValidationError) as e2:
                    last_error = f"{model}: invalid output after one correction: {_short(e2)}"
                    out.events.append(last_error)
                    break
            out.ok, out.result, out.model, out.usage = True, result, raw.model, raw.usage
            _last_good[provider.name] = model
            _resting_until.pop((provider.name, model), None)
            out.events.append(f"{model}: ok")
            out.seconds = time.monotonic() - t0
            cache.save(settings.cache_dir, key, {"result": result.model_dump(), "model": raw.model,
                                                 "usage": raw.usage, "mode": pdf.mode})
            return out
    out.error = f"all models failed; last: {last_error}"
    out.seconds = time.monotonic() - t0
    return out


class _LiveEvents(list):
    """A list that also reports each event as it happens (for live progress output)."""

    def __init__(self, callback, t0):
        super().__init__()
        self._cb, self._t0 = callback, t0

    def append(self, item):
        super().append(item)
        self._cb(f"{time.monotonic() - self._t0:6.1f}s  {item}")


def _merge_usage(first, second):
    """Return the corrected reply, carrying the token usage of both calls."""
    usage = {k: (first.usage.get(k) or 0) + (second.usage.get(k) or 0)
             for k in set(first.usage) | set(second.usage)}
    second.usage = usage
    return second


def _short(err):
    s = str(err).replace("\n", " ")
    return s[:400]
