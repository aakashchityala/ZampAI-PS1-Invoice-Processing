"""Model providers behind one small interface.

Every provider takes (system prompt, user prompt, page images, JSON schema, model) and returns raw
JSON text. Failures are classified into a few kinds so the extractor can decide what to do:

  transient          retry the same model after a short wait (connection resets, other 5xx)
  busy / slow        the model is overloaded (503) or didn't answer in time (504): move to the next model
                     now and rest this one for a few minutes
  quota              this model's quota is used up: try the next model
  model_unavailable  model id unknown or not offered on this tier: try the next model
  schema_rejected    the API refused the response schema: retry with the schema only in the prompt
  auth / billing     stop: the key or account needs attention
  bad_request        stop: something about the request itself is wrong
"""
import base64
import json
from dataclasses import dataclass, field
from pathlib import Path


class ProviderError(Exception):
    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


@dataclass
class RawResponse:
    text: str
    model: str
    usage: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- Gemini (optional free-tier fallback;
# the default provider is Claude, below)

class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key, models, timeout_s=90):
        if not api_key:
            raise ProviderError("auth", "GEMINI_API_KEY is not set. Add it to the .env file in the repo root.")
        from google import genai
        from google.genai import types
        self._types = types
        self._client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=int(timeout_s * 1000)))
        self.models = list(models)
        self.send_schema = True
        self.no_thinking_config = set()     # models that rejected our thinking setting

    def _thinking(self, model):
        """Extraction is copying, not reasoning: keep thinking to a minimum for speed."""
        t = self._types
        if model.startswith("gemini-2.5"):
            return t.ThinkingConfig(thinking_budget=0)
        return t.ThinkingConfig(thinking_level=t.ThinkingLevel.LOW)

    def ping(self):
        """A tiny request to the first model, to show the key and quota work before anyone uploads."""
        from google.genai import errors
        try:
            self._client.models.generate_content(model=self.models[0], contents=["Reply with OK."])
        except errors.APIError as e:
            raise self._classify(e) from e
        except Exception as e:
            raise ProviderError("transient", f"{type(e).__name__}: {e}") from e

    def call(self, system, prompt, images, schema, model):
        from google.genai import errors
        t = self._types
        contents = [t.Part.from_bytes(data=b, mime_type=m) for b, m in images] + [prompt]
        cfg = dict(system_instruction=system, temperature=0, response_mime_type="application/json")
        if self.send_schema:
            cfg["response_json_schema"] = schema
        for attempt in (1, 2):
            if model not in self.no_thinking_config:
                cfg["thinking_config"] = self._thinking(model)
            else:
                cfg.pop("thinking_config", None)
            try:
                resp = self._client.models.generate_content(model=model, contents=contents,
                                                            config=t.GenerateContentConfig(**cfg))
                break
            except errors.APIError as e:
                if getattr(e, "code", None) == 400 and "think" in str(e).lower() and attempt == 1:
                    self.no_thinking_config.add(model)      # this model doesn't take the setting: drop it
                    continue
                raise self._classify(e) from e
            except Exception as e:  # network-level failures (DNS, reset, client timeout)
                kind = "slow" if "timeout" in type(e).__name__.lower() or "timed out" in str(e).lower() else "transient"
                raise ProviderError(kind, f"{type(e).__name__}: {e}") from e
        text = resp.text or ""
        if not text.strip():
            raise ProviderError("transient", "empty response (possibly blocked or truncated)")
        um = getattr(resp, "usage_metadata", None)
        usage = {"input_tokens": getattr(um, "prompt_token_count", None),
                 "output_tokens": getattr(um, "candidates_token_count", None)} if um else {}
        return RawResponse(text=text, model=model, usage=usage)

    @staticmethod
    def _classify(e):
        code = getattr(e, "code", None) or 0
        msg = f"{code} {getattr(e, 'status', '')}: {getattr(e, 'message', '') or e}"
        low = msg.lower()
        if code == 503 or "high demand" in low or "overloaded" in low:
            return ProviderError("busy", msg)
        if code == 504 or "deadline" in low:
            return ProviderError("slow", msg)
        if code == 429 or "resource_exhausted" in low or "quota" in low:
            return ProviderError("quota", msg)
        if code == 404 or "not found" in low or "is not supported" in low or "not available" in low:
            return ProviderError("model_unavailable", msg)
        if code == 400 and ("schema" in low or "response_json_schema" in low):
            return ProviderError("schema_rejected", msg)
        if code in (401, 403) or "api key" in low or "permission" in low:
            return ProviderError("auth", msg)
        if code >= 500 or code in (408, 499):
            return ProviderError("transient", msg)
        return ProviderError("bad_request", msg)


# --------------------------------------------------------------------------- Claude

class AnthropicProvider:
    """Claude, with output constrained to the strict schema through output_config.format."""
    name = "anthropic"

    def __init__(self, api_key, model, timeout_s=90):
        if not api_key:
            raise ProviderError("auth", "ANTHROPIC_API_KEY is not set. Add it to the .env file in the repo root.")
        import anthropic
        from .schema import strict_json_schema
        self._anthropic = anthropic
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout_s, max_retries=0)
        self._strict_schema = strict_json_schema()
        self.models = [model]
        self.send_schema = True

    def _classify(self, e):
        a = self._anthropic
        if isinstance(e, a.AuthenticationError):
            return ProviderError("auth", str(e))
        if isinstance(e, a.NotFoundError):
            return ProviderError("model_unavailable", str(e))
        if isinstance(e, (a.RateLimitError, a.APITimeoutError, a.APIConnectionError, a.InternalServerError)):
            return ProviderError("transient", str(e))
        if isinstance(e, a.BadRequestError):
            low = str(e).lower()
            if "credit" in low:
                return ProviderError("billing", str(e))
            if "schema" in low or "output_config" in low:
                return ProviderError("schema_rejected", str(e))
            return ProviderError("bad_request", str(e))
        if isinstance(e, a.APIStatusError):
            return ProviderError("busy" if e.status_code == 529 else
                                 "transient" if e.status_code >= 500 else "bad_request", str(e))
        return ProviderError("transient", str(e))

    def ping(self):
        """One-token request: proves the key, the model and the account's credit all work (costs a fraction of a cent)."""
        try:
            self._client.messages.create(model=self.models[0], max_tokens=1,
                                         messages=[{"role": "user", "content": "Reply with OK."}])
        except self._anthropic.APIError as e:
            raise self._classify(e) from e

    def call(self, system, prompt, images, schema, model):
        content = [{"type": "image", "source": {"type": "base64", "media_type": m,
                                                 "data": base64.b64encode(b).decode()}} for b, m in images]
        content.append({"type": "text", "text": prompt})
        kwargs = dict(model=model, max_tokens=8000, system=system, messages=[{"role": "user", "content": content}])
        if self.send_schema:
            fmt = self._strict_schema if (schema or {}).get("title") == "ExtractionResult" else schema
            kwargs["output_config"] = {"format": {"type": "json_schema", "schema": fmt}}
        try:
            resp = self._client.messages.create(**kwargs)
        except self._anthropic.APIError as e:
            raise self._classify(e) from e
        if resp.stop_reason == "max_tokens":
            raise ProviderError("transient", "reply was cut off at max_tokens")
        if resp.stop_reason == "refusal":
            raise ProviderError("bad_request", "the model declined to process this document")
        text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
        if not text.strip():
            raise ProviderError("transient", f"empty reply (stop_reason={resp.stop_reason})")
        return RawResponse(text=text, model=model,
                           usage={"input_tokens": resp.usage.input_tokens, "output_tokens": resp.usage.output_tokens})


# --------------------------------------------------------------------------- Replay

class ReplayProvider:
    """Returns the answer key for known test files. For offline demos and tests only; it never
    reads the PDF, so it must not be used to judge extraction quality."""
    name = "replay"

    def __init__(self, answer_key_path):
        self.models = ["answer-key"]
        self.send_schema = True
        self._key = json.loads(Path(answer_key_path).read_text()) if Path(answer_key_path).exists() else {}
        self.source_name = None

    def call(self, system, prompt, images, schema, model):
        docs = self._key.get(self.source_name or "")
        if docs is None:
            raise ProviderError("bad_request", f"replay has no recorded answer for {self.source_name!r}")
        return RawResponse(text=json.dumps({"documents": docs}), model=model)


def make_provider(settings, name=None):
    name = (name or settings.llm_provider).lower()
    if name == "gemini":
        return GeminiProvider(settings.gemini_api_key, settings.gemini_models, settings.request_timeout_s)
    if name in ("anthropic", "claude"):
        return AnthropicProvider(settings.anthropic_api_key, settings.anthropic_model, settings.request_timeout_s)
    if name == "replay":
        return ReplayProvider(settings.test_invoices_dir / "expected_extractions.json")
    raise ProviderError("bad_request", f"Unknown LLM_PROVIDER {name!r}. Use gemini, anthropic or replay.")
