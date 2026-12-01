"""Real vendor-email sending: always to the demo inbox, text taken from the saved decision, at most once."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app import mailer  # noqa: E402

INBOX = "demo.inbox@example.com"
BASE = {"to": INBOX, "resend_key": "", "smtp_host": "", "smtp_port": 587, "smtp_user": "", "smtp_password": "",
        "from": ""}


class FakeHttp:
    def __init__(self, status=200):
        self.status, self.calls = status, []

    def post(self, url, **kw):
        self.calls.append((url, kw))
        return type("R", (), {"status_code": self.status, "text": "nope"})()


class FakeSmtp:
    sent = []

    def __init__(self, host, port, timeout):
        self.host = host

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self):
        pass

    def login(self, user, password):
        pass

    def send_message(self, msg):
        FakeSmtp.sent.append(msg)


def test_off_without_inbox_or_credentials():
    assert mailer.method(BASE) is None
    assert mailer.method(BASE | {"to": "", "resend_key": "k"}) is None
    with pytest.raises(mailer.MailError, match="not configured"):
        mailer.send("ar@vendor.example", "S", "B", s=BASE)


def test_resend_goes_to_the_demo_inbox_not_the_vendor():
    http = FakeHttp()
    out = mailer.send("ar@vendor.example", "Invoice X", "Please fix.", s=BASE | {"resend_key": "k"}, http=http)
    (url, kw), = http.calls
    assert out == INBOX and kw["json"]["to"] == [INBOX]
    assert "ar@vendor.example" in kw["json"]["text"] and kw["json"]["text"].endswith("Please fix.")


def test_smtp_goes_to_the_demo_inbox():
    s = BASE | {"smtp_host": "smtp.gmail.com", "smtp_user": "me@gmail.com", "smtp_password": "app-pass"}
    assert mailer.method(s) == "smtp"
    mailer.send("ar@vendor.example", "Invoice X", "Please fix.", s=s, smtp=FakeSmtp)
    assert FakeSmtp.sent[-1]["To"] == INBOX


def test_provider_refusal_is_a_mail_error():
    with pytest.raises(mailer.MailError, match="401"):
        mailer.send("a@b.example", "S", "B", s=BASE | {"resend_key": "k"}, http=FakeHttp(401))


def test_masked_address():
    assert mailer.masked("aakash@gmail.com") == "a•••@gmail.com" and mailer.masked("") == ""


@pytest.fixture
def client(tmp_path, monkeypatch):
    """The API on a throwaway database, with one rejected invoice that has a drafted vendor email."""
    from app import db
    monkeypatch.setattr(db.Store.__init__, "__defaults__", (tmp_path / "ap.db", None))
    from fastapi.testclient import TestClient

    from app import api
    from app.config import Settings
    from app.extraction.providers import make_provider
    from app.pipeline import process_file
    store = db.Store(tmp_path / "ap.db")
    monkeypatch.setattr(api, "store", store)
    s = Settings()
    s.llm_provider, s.cache_dir, s.ai_explanations = "replay", tmp_path / "cache", False
    run = process_file(ROOT / "03_test_invoices/headline/06_math_error_deccan.pdf", store=store,
                       provider=make_provider(s, "replay"), settings=s, source_name="headline/06_math_error_deccan.pdf")
    assert run["documents"][0]["vendor_email"]["body"]
    sent = []
    monkeypatch.setattr(mailer, "send", lambda to, subj, body: sent.append((to, subj, body)) or INBOX)
    return TestClient(api.app), run["run_id"], sent


def test_send_uses_the_saved_draft_and_only_once(client):
    c, run_id, sent = client
    r = c.post(f"/api/runs/{run_id}/documents/1/send-email", json={"body": "attacker text"})
    assert r.status_code == 200 and r.json()["delivered_to"] == "d•••@example.com"
    (to, subject, body), = sent
    assert to.endswith(".example") and "attacker" not in body and "DPI/26-27/1063" in subject + body
    assert c.post(f"/api/runs/{run_id}/documents/1/send-email").status_code == 409
    assert len(sent) == 1


def test_no_draft_no_send(client):
    c, run_id, sent = client
    assert c.post(f"/api/runs/{run_id}/documents/9/send-email").status_code == 404 and not sent
