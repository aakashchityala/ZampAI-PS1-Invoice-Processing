"""Settings, read from the environment and the repo-root .env file."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
load_dotenv(REPO_ROOT / ".env")

# Run 04_scripts/check_gemini_models.py to benchmark these on your key and get a recommended order.
DEFAULT_GEMINI_MODELS = ("gemini-3.5-flash-lite,gemini-2.5-flash,gemini-3.6-flash,gemini-2.5-flash-lite,"
                         "gemini-3.1-flash-lite,gemini-3.5-flash,gemini-3.7-flash,gemini-3.8-flash")


def _list(value):
    return [v.strip() for v in value.split(",") if v.strip()]


@dataclass
class Settings:
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "anthropic").strip().lower())
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    # Tried in order: if a model is unavailable or out of free quota, the next one is used.
    gemini_models: list = field(default_factory=lambda: _list(os.getenv("GEMINI_MODELS", DEFAULT_GEMINI_MODELS)))
    anthropic_api_key: str = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", "").strip())
    anthropic_model: str = field(default_factory=lambda: os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5").strip())
    cache_dir: Path = field(default_factory=lambda: Path(os.getenv("CACHE_DIR", REPO_ROOT / ".cache" / "extractions")))
    test_invoices_dir: Path = REPO_ROOT / "03_test_invoices"
    # Second AI step: writes the explanation and vendor email from the decision facts (never decides).
    ai_explanations: bool = field(default_factory=lambda: os.getenv("AI_EXPLANATIONS", "on").strip().lower()
                                  in ("1", "on", "true", "yes"))
    narrator_model: str = field(default_factory=lambda: os.getenv("NARRATOR_MODEL", "claude-haiku-5-5").strip())
    request_timeout_s: float = field(default_factory=lambda: float(os.getenv("LLM_TIMEOUT_S", "90")))


def get_settings():
    return Settings()
