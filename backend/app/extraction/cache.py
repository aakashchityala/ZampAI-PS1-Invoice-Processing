"""Disk cache of validated extractions, keyed by file hash + provider + prompt version.

The same file is never paid for twice, and demo files keep working if the API is down.
"""
import json
import time
from pathlib import Path


def key_for(sha256, provider, prompt_version):
    return f"{sha256[:24]}-{provider}-{prompt_version}"


def load(cache_dir, key):
    p = Path(cache_dir) / f"{key}.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def save(cache_dir, key, payload):
    d = Path(cache_dir)
    d.mkdir(parents=True, exist_ok=True)
    payload = dict(payload, saved_at=time.strftime("%Y-%m-%dT%H:%M:%S"))
    tmp = d / f"{key}.json.tmp"
    tmp.write_text(json.dumps(payload, indent=2))
    tmp.replace(d / f"{key}.json")
