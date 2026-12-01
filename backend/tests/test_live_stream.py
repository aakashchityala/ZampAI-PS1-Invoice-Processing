"""The live run view: a viewer who leaves and comes back must not see the run start over."""
import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

DELAY_MS = 60


@pytest.fixture
def client(tmp_path, monkeypatch):
    from app import db
    monkeypatch.setattr(db.Store.__init__, "__defaults__", (tmp_path / "ap.db", None))
    from fastapi.testclient import TestClient

    from app import api
    monkeypatch.setattr(api, "store", db.Store(tmp_path / "ap.db"))
    monkeypatch.setattr(api, "STAGE_DELAY_MS", DELAY_MS)
    monkeypatch.setattr(api, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(api.SETTINGS, "llm_provider", "replay")
    monkeypatch.setattr(api.SETTINGS, "ai_explanations", False)
    monkeypatch.setattr(api.SETTINGS, "cache_dir", tmp_path / "cache")
    return TestClient(api.app), api


def watch(c, run_id):
    """Read the whole event stream; return (events, seconds it took)."""
    t0, events = time.monotonic(), []
    with c.stream("GET", f"/api/runs/{run_id}/events") as r:
        for line in r.iter_lines():
            if line.startswith("data: ") and line != "data: {}":
                events.append(json.loads(line[6:]))
    return events, time.monotonic() - t0


def test_coming_back_shows_progress_so_far_at_once(client):
    c, api = client
    run_id = c.post("/api/runs", data={"sample": "headline/01_happy_path_greenleaf.pdf"}).json()["run_id"]
    first, took_first = watch(c, run_id)                    # stayed on the page the whole time
    stages = sum(e["type"] == "stage" for e in first)
    assert stages >= 5 and took_first >= stages * DELAY_MS / 1000 * 0.8     # paced, so it is watchable

    again, took_again = watch(c, run_id)                    # left and came back after it finished
    assert [e["type"] for e in again] == [e["type"] for e in first]          # the same run, not a new one
    assert took_again < took_first / 3                      # no replay at the original pace


def test_coming_back_mid_run_only_waits_for_the_rest(client):
    c, api = client
    run_id = c.post("/api/runs", data={"sample": "headline/03_two_pos_apex.pdf"}).json()["run_id"]
    job = api.jobs[run_id]
    while not job.done:
        time.sleep(0.01)
    total = job.release_at[-1] - job.created                # how long a viewer who stayed would watch
    time.sleep(total / 2)                                   # away for half of it
    events, took = watch(c, run_id)
    assert took < total * 0.75                              # only the remaining half, give or take
    # Each event says how old the run is, so the page shows true elapsed time, not time since it reopened.
    assert events[0]["type"] == "run_started" and events[0]["now"] >= total / 2


def test_slow_ai_steps_say_when_they_started(client):
    c, api = client
    run_id = c.post("/api/runs", data={"sample": "headline/01_happy_path_greenleaf.pdf"}).json()["run_id"]
    events, _ = watch(c, run_id)
    started = [(e["stage"], e["doc_index"]) for e in events if e["type"] == "stage_started"]
    assert started == [("extraction", 0), ("explanation", 1)]
