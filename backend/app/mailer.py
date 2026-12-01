"""Send the drafted vendor email, for real, to ONE demo inbox.

Every email goes to EMAIL_DELIVER_TO, never to the vendor: the vendor's address (from the vendor master)
is written at the top of the body instead. A person clicks Send; nothing is sent automatically.

Two ways to send, picked by which settings are present:
  RESEND_API_KEY                       Resend over HTTPS (works on hosts that block SMTP, e.g. Render free)
  SMTP_HOST, SMTP_USER, SMTP_PASSWORD  any SMTP server, e.g. Gmail with an app password
With neither, or without EMAIL_DELIVER_TO, sending is off and the UI offers "Mark as sent" instead.
"""
import os
import smtplib
from email.message import EmailMessage

import httpx


class MailError(Exception):
    pass


def settings():
    return {
        "to": os.getenv("EMAIL_DELIVER_TO", "").strip(),
        "resend_key": os.getenv("RESEND_API_KEY", "").strip(),
        "smtp_host": os.getenv("SMTP_HOST", "").strip(),
        "smtp_port": int(os.getenv("SMTP_PORT", "587")),
        "smtp_user": os.getenv("SMTP_USER", "").strip(),
        "smtp_password": os.getenv("SMTP_PASSWORD", "").strip(),
        "from": os.getenv("EMAIL_FROM", "").strip(),
    }


def method(s=None):
    s = s or settings()
    if not s["to"]:
        return None
    if s["resend_key"]:
        return "resend"
    if s["smtp_host"] and s["smtp_user"] and s["smtp_password"]:
        return "smtp"
    return None


def masked(address):
    """you@gmail.com -> y•••@gmail.com, so a public page doesn't show the full inbox address."""
    name, _, domain = address.partition("@")
    return f"{name[:1]}•••@{domain}" if domain else ""


def compose(vendor_address, subject, body):
    note = (f"[Demo copy. In production this email goes to {vendor_address}, the address in the vendor master.]"
            "\n\n")
    return subject, note + body


def send(vendor_address, subject, body, s=None, http=None, smtp=None):
    """Deliver to the demo inbox. Returns the address it went to. Raises MailError on any failure."""
    s = s or settings()
    how = method(s)
    if not how:
        raise MailError("email sending is not configured")
    subject, text = compose(vendor_address, subject, body)
    try:
        if how == "resend":
            r = (http or httpx).post("https://api.resend.com/emails", timeout=20,
                                     headers={"Authorization": f"Bearer {s['resend_key']}"},
                                     json={"from": s["from"] or "Invoice Agent <onboarding@resend.dev>",
                                           "to": [s["to"]], "subject": subject, "text": text})
            if r.status_code >= 300:
                raise MailError(f"Resend refused the email ({r.status_code}): {r.text[:200]}")
        else:
            msg = EmailMessage()
            msg["From"] = s["from"] or s["smtp_user"]
            msg["To"] = s["to"]
            msg["Subject"] = subject
            msg.set_content(text)
            with (smtp or smtplib.SMTP)(s["smtp_host"], s["smtp_port"], timeout=20) as server:
                server.starttls()
                server.login(s["smtp_user"], s["smtp_password"])
                server.send_message(msg)
    except MailError:
        raise
    except Exception as e:                                             # noqa: BLE001 - network, auth, TLS
        raise MailError(f"could not send: {str(e)[:200]}") from e
    return s["to"]
