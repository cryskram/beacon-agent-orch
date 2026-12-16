import pytest

from beacon.notify import NOTIFIERS
from beacon.notify.email import send_email


class FakeSMTP:
    """Stands in for smtplib.SMTP; records constructor args and the sent message."""
    instances: list["FakeSMTP"] = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port, self.timeout = host, port, timeout
        self.sent, self.quit = [], False
        self.starttls_calls = 0
        self.login_args = None
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.quit = True
        return False

    def send_message(self, msg):
        self.sent.append(msg)

    def starttls(self):
        self.starttls_calls += 1

    def login(self, user, password):
        self.login_args = (user, password)


@pytest.fixture(autouse=True)
def fake_smtp(monkeypatch):
    FakeSMTP.instances = []
    for var in ("SMTP_HOST", "SMTP_PORT", "SMTP_FROM", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr("smtplib.SMTP", FakeSMTP)
    return FakeSMTP


def _message(**over):
    msg = {
        "event": "incident.opened",
        "monitor": {"id": 1, "name": "Shop", "type": "http", "target": "https://shop.test/health"},
        "incident": {"id": 7, "started_at": "2026-01-01T00:00:00+00:00",
                     "resolved_at": None, "cause": "timeout after 10s"},
        "text": "[DOWN] Shop (https://shop.test/health): timeout after 10s",
    }
    msg.update(over)
    return msg


def _sent():
    return FakeSMTP.instances[-1].sent[-1]


def test_registered():
    assert NOTIFIERS["email"] is send_email


def test_sends_headers_and_body():
    send_email({"to": "ops@example.com"}, _message())
    smtp = FakeSMTP.instances[-1]
    msg = _sent()
    assert smtp.host == "localhost" and smtp.port == 1025 and smtp.timeout == 10
    assert smtp.quit and not smtp.starttls_calls
    assert msg["From"] == "beacon@localhost"
    assert msg["To"] == "ops@example.com"
    assert msg["Subject"] == "[DOWN] Shop (https://shop.test/health): timeout after 10s"
    body = msg.get_body(preferencelist=("plain",)).get_content()
    assert "Monitor: Shop" in body and "Target: https://shop.test/health" in body
    assert "Cause: timeout after 10s" in body
    assert "Started at: 2026-01-01T00:00:00+00:00" in body
    assert "Resolved at: n/a" in body


def test_multiple_recipients():
    send_email({"to": "a@example.com, b@example.com ,c@example.com"}, _message())
    assert [str(a) for a in _sent()["To"].addresses] == ["a@example.com", "b@example.com", "c@example.com"]


def test_html_alternative():
    send_email({"to": "ops@example.com"}, _message())
    msg = _sent()
    assert msg.is_multipart()
    html = msg.get_body(preferencelist=("html",)).get_content()
    assert html.startswith("<html>") and "<b>Monitor:</b> Shop" in html
    assert "https://shop.test/health" in html


def test_resolved_message():
    m = _message(event="incident.resolved", text="[RECOVERED] Shop")
    m["incident"] = {"id": 7, "started_at": "2026-01-01T00:00:00+00:00",
                     "resolved_at": "2026-01-01T01:00:00+00:00", "cause": None}
    send_email({"to": "ops@example.com"}, m)
    body = _sent().get_body(preferencelist=("plain",)).get_content()
    assert "Status: RECOVERED" in body and "Resolved at: 2026-01-01T01:00:00+00:00" in body
    assert "Cause: n/a" in body


def test_env_read_at_send_time(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "mailpit")
    monkeypatch.setenv("SMTP_PORT", "1125")
    monkeypatch.setenv("SMTP_FROM", "alerts@beacon.test")
    send_email({"to": "ops@example.com"}, _message())
    smtp = FakeSMTP.instances[-1]
    assert smtp.host == "mailpit" and smtp.port == 1125
    assert _sent()["From"] == "alerts@beacon.test"


def test_auth_path(monkeypatch):
    monkeypatch.setenv("SMTP_USER", "robot")
    monkeypatch.setenv("SMTP_PASSWORD", "s3cret")
    send_email({"to": "ops@example.com"}, _message())
    smtp = FakeSMTP.instances[-1]
    assert smtp.starttls_calls == 1 and smtp.login_args == ("robot", "s3cret")


def test_no_recipient_raises():
    with pytest.raises(ValueError):
        send_email({}, _message())
    assert not FakeSMTP.instances  # never connects when there is nobody to mail
