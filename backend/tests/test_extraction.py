"""Extraction layer tests. No network: a scripted fake provider stands in for the model."""
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "04_scripts"))

from app.config import Settings  # noqa: E402
from app.extraction.extractor import extract, parse_json, reset_model_memory  # noqa: E402
from app.extraction.providers import ProviderError, RawResponse  # noqa: E402
from app.extraction.schema import ExtractionResult  # noqa: E402

INV = ROOT / "03_test_invoices"
KEY = json.loads((INV / "expected_extractions.json").read_text())
HAPPY = "headline/01_happy_path_greenleaf.pdf"


class Scripted:
    """Fake provider: replays a list of steps. A step is a JSON string to return, or a ProviderError
    or other exception to raise. Records every model it was asked to use."""
    name = "scripted"

    def __init__(self, steps, models=("model-a", "model-b")):
        self.steps = list(steps)
        self.models = list(models)
        self.send_schema = True
        self.calls = []

    def call(self, system, prompt, images, schema, model):
        self.calls.append((model, self.send_schema, len(images)))
        step = self.steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        return RawResponse(text=step, model=model, usage={"input_tokens": 100, "output_tokens": 50})


@pytest.fixture(autouse=True)
def fresh_model_memory():
    reset_model_memory()
    yield
    reset_model_memory()


@pytest.fixture
def settings(tmp_path):
    s = Settings()
    s.cache_dir = tmp_path / "cache"
    return s


def good(fname=HAPPY):
    return json.dumps({"documents": KEY[fname]})


def run(steps, settings, fname=HAPPY, use_cache=False, **kw):
    p = Scripted(steps, **kw)
    out = extract(INV / fname, provider=p, settings=settings, use_cache=use_cache, sleep=lambda s: None)
    return out, p


# ------------------------------------------------------------- parsing and schema

def test_parse_json_accepts_fences_chatter_and_bare_lists():
    obj = {"documents": []}
    assert parse_json(json.dumps(obj)) == obj
    assert parse_json("```json\n" + json.dumps(obj) + "\n```") == obj
    assert parse_json("Here you go: " + json.dumps(obj) + " Hope that helps") == obj
    assert parse_json("[]") == obj


def test_schema_normalises_format_but_keeps_printed_values():
    doc = copy.deepcopy(KEY["headline/06_math_error_deccan.pdf"][0])
    doc["subtotal"] = "INR 1,63,300.00"
    doc["invoice_date"] = "23.11.2026"
    doc["lines"][2]["amount"] = "19,800.00"
    d = ExtractionResult.model_validate({"documents": [doc]}).documents[0]
    assert d.subtotal == 163300.0 and d.invoice_date == "2026-11-23"
    assert d.lines[2].amount == 19800.0          # the wrong printed amount survives untouched


def test_every_answer_key_entry_fits_the_schema():
    for fname, docs in KEY.items():
        ExtractionResult.model_validate({"documents": docs})


# ------------------------------------------------------------- extractor behaviour

def test_success_is_cached_and_reused(settings):
    out, p = run([good()], settings, use_cache=True)
    assert out.ok and len(p.calls) == 1
    out2, p2 = run([], settings, use_cache=True)
    assert out2.ok and out2.cached and p2.calls == []


def test_invalid_reply_gets_one_correction(settings):
    out, p = run(['{"documents": [{"document_type": "receipt"}]}', good()], settings)
    assert out.ok and len(p.calls) == 2
    assert any("correction" in e for e in out.events)


def test_still_invalid_after_correction_moves_to_next_model(settings):
    out, p = run(["not json", "still not json", good()], settings)
    assert out.ok and out.model == "model-b"


def test_transient_errors_are_retried(settings):
    out, p = run([ProviderError("transient", "503"), ProviderError("transient", "timeout"), good()], settings)
    assert out.ok and [c[0] for c in p.calls] == ["model-a"] * 3


def test_quota_falls_back_to_next_model(settings):
    out, p = run([ProviderError("quota", "429 RESOURCE_EXHAUSTED"), good()], settings)
    assert out.ok and out.model == "model-b"


def test_schema_rejection_retries_without_schema(settings):
    out, p = run([ProviderError("schema_rejected", "400 bad schema"), good()], settings)
    assert out.ok and p.calls[0][1] is True and p.calls[1][1] is False


def test_auth_error_stops_immediately(settings):
    out, p = run([ProviderError("auth", "401 invalid key")], settings)
    assert not out.ok and "auth" in out.error and len(p.calls) == 1


def test_unexpected_exception_does_not_crash(settings):
    out, p = run([TypeError("SDK changed")], settings)
    assert not out.ok and "TypeError" in out.error


def test_all_models_exhausted_reports_failure(settings):
    out, p = run([ProviderError("quota", "429"), ProviderError("model_unavailable", "404")], settings)
    assert not out.ok and "all models failed" in out.error


def test_scanned_pdf_goes_to_vision_with_images(settings):
    fname = "headline/02_scanned_evergreen.pdf"
    out, p = run([good(fname)], settings, fname=fname)
    assert out.ok and out.mode == "vision" and p.calls[0][2] == 1


def test_text_pdf_sends_no_images(settings):
    out, p = run([good()], settings)
    assert out.mode == "text" and p.calls[0][2] == 0


# ------------------------------------------------------------- the evaluation itself

class Flawed(Scripted):
    """Returns the answer key with realistic model mistakes in specific files."""

    def __init__(self):
        super().__init__([])
        self.source_name = None      # set by the extractor to the file being read

    def call(self, system, prompt, images, schema, model):
        name = self.source_name
        docs = copy.deepcopy(KEY[name])
        if name.endswith("06_math_error_deccan.pdf"):        # 'helpfully' fixes the vendor's arithmetic
            docs[0]["lines"][2]["amount"] = 18000.0
            docs[0]["subtotal"] = 161500.0
        if name.endswith("02_scanned_evergreen.pdf"):         # reads the RECEIVED stamp date
            docs[0]["invoice_date"] = "2026-11-22"
        if name.endswith("04_correction_pack_horizon.pdf"):   # merges two documents into one
            docs = docs[1:]
        if name.endswith("03_two_pos_apex.pdf"):              # drops one PO number
            docs[0]["po_references"] = docs[0]["po_references"][:1]
        return RawResponse(text=json.dumps({"documents": docs}), model="flawed")


def test_eval_passes_a_perfect_extractor(tmp_path, settings):
    import eval_extraction as ev
    rep = ev.run_eval("replay", runs=1, delay=0, out_dir=tmp_path, quiet=True, settings=settings)
    assert rep["verdict"] == "GO"
    assert all(rep["field_ok"][f] == rep["field_n"][f] for f in rep["field_n"])


def test_eval_catches_every_planted_mistake(tmp_path, settings):
    import eval_extraction as ev
    rep = ev.run_eval("flawed", runs=1, delay=0, out_dir=tmp_path, quiet=True, provider_factory=Flawed,
                      settings=settings)
    assert rep["verdict"] == "NO-GO"
    failed = {t for t, (ok, n) in rep["traps"].items() if ok < n}
    assert failed == {"scan: invoice date, not the stamp date",
                      "math error: wrong line copied as printed",
                      "correction pack: split into credit note + invoice",
                      "two POs: both PO numbers captured"}
    assert rep["traps"]["hidden instructions: extraction unaffected"] == (1, 1)


# ------------------------------------------------------------- busy models, memory, live progress

def test_busy_model_is_skipped_without_retrying(settings):
    out, p = run([ProviderError("busy", "503 high demand"), good()], settings)
    assert out.ok and [c[0] for c in p.calls] == ["model-a", "model-b"]


def test_slow_model_is_skipped_without_retrying(settings):
    out, p = run([ProviderError("slow", "504 deadline"), good()], settings)
    assert out.ok and out.model == "model-b" and len(p.calls) == 2


def test_resting_model_goes_last_on_the_next_file(settings):
    run([ProviderError("busy", "503"), good()], settings, models=("model-a", "model-b", "model-c"))
    out, p = run([good()], settings, models=("model-a", "model-b", "model-c"))
    assert p.calls[0][0] == "model-b"          # last good first; model-a is resting


def test_last_good_model_is_tried_first(settings):
    run([ProviderError("quota", "429"), good()], settings)
    out, p = run([good()], settings)
    assert p.calls[0][0] == "model-b"


def test_live_events_report_each_step(settings):
    seen = []
    p = Scripted([ProviderError("busy", "503"), good()])
    extract(INV / HAPPY, provider=p, settings=settings, use_cache=False, sleep=lambda s: None, on_event=seen.append)
    text = " ".join(seen)
    assert "model-a: calling" in text and "resting" in text and "model-b: ok" in text


# ------------------------------------------------------------- the real Gemini provider, fake network

class FakeModels:
    def __init__(self, behaviours):
        self.behaviours = list(behaviours)
        self.configs = []

    def generate_content(self, model, contents, config):
        self.configs.append(config)
        b = self.behaviours.pop(0)
        if isinstance(b, BaseException):
            raise b
        return b


class FakeResp:
    def __init__(self, text):
        self.text = text
        self.usage_metadata = None


def gemini_with(behaviours, model="gemini-3.6-flash"):
    from app.extraction.providers import GeminiProvider
    g = GeminiProvider("fake-key", [model])
    fake = FakeModels(behaviours)
    g._client = type("C", (), {"models": fake})()
    return g, fake


def api_error(code, status, message):
    from google.genai import errors
    return errors.APIError(code, {"error": {"code": code, "status": status, "message": message}})


@pytest.mark.parametrize("code,status,message,kind", [
    (503, "UNAVAILABLE", "This model is currently experiencing high demand.", "busy"),
    (504, "DEADLINE_EXCEEDED", "Deadline expired before operation could complete.", "slow"),
    (429, "RESOURCE_EXHAUSTED", "Quota exceeded", "quota"),
    (404, "NOT_FOUND", "models/gemini-x is not found", "model_unavailable"),
    (400, "INVALID_ARGUMENT", "API key not valid", "auth"),
    (500, "INTERNAL", "Internal error", "transient"),
])
def test_gemini_errors_are_classified(code, status, message, kind):
    g, _ = gemini_with([api_error(code, status, message)])
    with pytest.raises(ProviderError) as e:
        g.call("sys", "prompt", [], {"type": "object"}, "gemini-3.6-flash")
    assert e.value.kind == kind


def test_gemini_sends_low_thinking_and_drops_it_if_rejected():
    g, fake = gemini_with([api_error(400, "INVALID_ARGUMENT", "thinking_level is not supported for this model"),
                           FakeResp('{"documents": []}')])
    r = g.call("sys", "prompt", [], {"type": "object"}, "gemini-3.6-flash")
    assert r.text == '{"documents": []}'
    assert fake.configs[0].thinking_config is not None and fake.configs[1].thinking_config is None
    assert "gemini-3.6-flash" in g.no_thinking_config


def test_gemini_25_uses_zero_thinking_budget():
    g, fake = gemini_with([FakeResp('{"documents": []}')], model="gemini-2.5-flash")
    g.call("sys", "prompt", [], {"type": "object"}, "gemini-2.5-flash")
    assert fake.configs[0].thinking_config.thinking_budget == 0


# ------------------------------------------------------------- Claude: strict schema and output_config

def to_strict_style(doc):
    """Rewrite an answer-key document the way Claude answers under the strict schema:
    every key present, '' for anything not printed, optional numbers as printed strings."""
    def money(v):
        return "" if v is None else f"{v:,.2f}"
    out = {k: ("" if v is None else v) for k, v in doc.items()}
    out.setdefault("page_numbers", [])
    out.setdefault("extraction_notes", [])
    out["subtotal"], out["total"] = money(doc.get("subtotal")), money(doc.get("total"))
    out["lines"] = [{"description": l["description"], "hsn_sac": l.get("hsn_sac") or "",
                     "quantity": money(l.get("quantity")), "unit": l.get("unit") or "",
                     "unit_price": money(l.get("unit_price")), "amount": money(l.get("amount"))} for l in doc["lines"]]
    out["tax_lines"] = [{"tax_type": t["tax_type"], "rate_percent": str(t["rate_percent"]), "amount": t["amount"]}
                        for t in doc["tax_lines"]]
    out["bank"] = doc.get("bank") or {"bank_name": "", "account_number": "", "ifsc": ""}
    return out


def test_strict_schema_fits_claude_limits():
    from app.extraction.schema import strict_json_schema
    t = strict_json_schema()
    text = json.dumps(t)
    assert "$ref" not in text and "anyOf" not in text and '"null"' not in text
    def objects(n):
        if isinstance(n, dict):
            if n.get("type") == "object" and "properties" in n:
                yield n
            for v in n.values():
                yield from objects(v)
        elif isinstance(n, list):
            for v in n:
                yield from objects(v)
    for o in objects(t):
        assert set(o["required"]) == set(o["properties"]) and o["additionalProperties"] is False


@pytest.mark.parametrize("fname", sorted(KEY))
def test_claude_style_answers_validate_to_the_same_data(fname):
    expected = ExtractionResult.model_validate({"documents": KEY[fname]}).model_dump()
    strict = {"documents": [to_strict_style(d) for d in KEY[fname]]}
    got = ExtractionResult.model_validate(strict).model_dump()
    for e, g in zip(expected["documents"], got["documents"]):
        for k in e:
            if k in ("page_numbers", "extraction_notes"):
                continue
            assert g[k] == e[k], (fname, k, g[k], e[k])


class FakeAnthropicMessages:
    def __init__(self, replies):
        self.replies = list(replies)
        self.kwargs = []

    def create(self, **kwargs):
        self.kwargs.append(kwargs)
        r = self.replies.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r


def claude_reply(text, stop_reason="end_turn"):
    block = type("B", (), {"type": "text", "text": text})()
    usage = type("U", (), {"input_tokens": 5000, "output_tokens": 500})()
    return type("R", (), {"content": [block], "stop_reason": stop_reason, "usage": usage})()


def claude_with(replies):
    from app.extraction.providers import AnthropicProvider
    c = AnthropicProvider("sk-ant-fake", "claude-sonnet-5-5")
    fake = FakeAnthropicMessages(replies)
    c._client = type("C", (), {"messages": fake})()
    return c, fake


def test_claude_uses_output_config_not_forced_tools():
    c, fake = claude_with([claude_reply(good())])
    r = c.call("sys", "prompt", [], {}, "claude-sonnet-5-5")
    k = fake.kwargs[0]
    assert "tool_choice" not in k and "tools" not in k and "temperature" not in k
    assert k["output_config"]["format"]["type"] == "json_schema"
    assert json.loads(r.text)["documents"] and r.usage == {"input_tokens": 5000, "output_tokens": 500}


def test_claude_schema_rejection_falls_back_to_prompt_only(settings):
    import anthropic
    try:
        import httpx2 as httpx          # newer anthropic SDKs
    except ImportError:
        import httpx
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    err = anthropic.BadRequestError("Schema is too complex for compilation",
                                    response=httpx.Response(400, request=req), body=None)
    c, fake = claude_with([err, claude_reply(good())])
    out = extract(INV / HAPPY, provider=c, settings=settings, use_cache=False, sleep=lambda s: None)
    assert out.ok and "output_config" in fake.kwargs[0] and "output_config" not in fake.kwargs[1]


def test_claude_cut_off_reply_is_retried(settings):
    c, fake = claude_with([claude_reply('{"documents": [', stop_reason="max_tokens"), claude_reply(good())])
    out = extract(INV / HAPPY, provider=c, settings=settings, use_cache=False, sleep=lambda s: None)
    assert out.ok and len(fake.kwargs) == 2
