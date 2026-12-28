from uuid import uuid4

from app.automation.notifications import (
    SmtpTestEmailSender,
    build_information_requested_notification,
)


class Relay:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        pass

    def starttls(self, *, context):
        assert context.check_hostname
        self.calls.append("tls")

    def login(self, user, password):
        assert (user, password) == ("mailer", "fake-password")
        self.calls.append("login")

    def send_message(self, message):
        assert message["From"] == "notices@example.test"
        assert message["Message-ID"].endswith("@example.test>")
        self.calls.append("send")


def test_configured_smtp_negotiates_tls_before_sending_credentials(monkeypatch):
    relay = Relay()
    monkeypatch.setenv("CIM_SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("CIM_SMTP_PORT", "587")
    monkeypatch.setenv("CIM_SMTP_TLS", "starttls")
    monkeypatch.setenv("CIM_SMTP_USER", "mailer")
    monkeypatch.setenv("CIM_SMTP_PASSWORD", "fake-password")
    monkeypatch.setenv("CIM_SMTP_FROM", "notices@example.test")

    def connect(host, port, *, timeout):
        assert (host, port) == ("smtp.example.test", 587)
        assert timeout > 0
        return relay

    monkeypatch.setattr("app.automation.notifications.smtplib.SMTP", connect)
    email = build_information_requested_notification(uuid4(), uuid4(), "reporter@example.test")
    result = SmtpTestEmailSender().send(email)
    assert result.status == "sent"
    assert relay.calls == ["tls", "login", "send"]


def test_smtp_refuses_authentication_over_plain_transport(monkeypatch):
    monkeypatch.setenv("CIM_SMTP_TLS", "none")
    monkeypatch.setenv("CIM_SMTP_USER", "mailer")
    monkeypatch.setenv("CIM_SMTP_PASSWORD", "fake-password")

    def reject_connection(*_args, **_kwargs):
        raise AssertionError("SMTP connection should not be opened")

    monkeypatch.setattr("app.automation.notifications.smtplib.SMTP", reject_connection)
    email = build_information_requested_notification(uuid4(), uuid4(), "reporter@example.test")
    assert SmtpTestEmailSender().send(email).status == "failed"
