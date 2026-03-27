from unittest.mock import patch

import pytest

from app.services.chatgpt import OAuthManager, settings


class _FakeResponse:
    def raise_for_status(self):
        return None

    def json(self):
        return {"access_token": "access-token", "refresh_token": "refresh-token"}


class _FakeAsyncClient:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, *args, **kwargs):
        return _FakeResponse()


class _FakeServer:
    def __init__(self):
        self.auth_code = None
        self.received_state = None

    def handle_request(self):
        self.auth_code = "auth-code"
        self.received_state = "oauth-state"


@pytest.mark.asyncio
async def test_oauth_login_offloads_http_request_handling(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_CODEX_CLIENT_ID", "client-id")
    monkeypatch.setattr(settings, "OPENAI_CODEX_AUTH_URL", "https://example.com/auth")
    monkeypatch.setattr(settings, "OPENAI_CODEX_TOKEN_URL", "https://example.com/token")
    monkeypatch.setattr(settings, "OPENAI_CODEX_REDIRECT_URI", "http://localhost:1455/auth/callback")
    monkeypatch.setattr(settings, "OPENAI_CODEX_CALLBACK_BIND_HOST", "0.0.0.0")
    monkeypatch.setattr(settings, "OPENAI_CODEX_CALLBACK_PORT", 1455)

    fake_server = _FakeServer()
    to_thread_calls = []

    async def fake_to_thread(func, *args, **kwargs):
        to_thread_calls.append(func)
        return func(*args, **kwargs)

    with (
        patch("app.services.chatgpt.secrets.token_urlsafe", side_effect=["verifier", "oauth-state"]),
        patch("app.services.chatgpt.webbrowser.open", return_value=True),
        patch("app.services.chatgpt.HTTPServer", return_value=fake_server),
        patch("app.services.chatgpt.asyncio.to_thread", side_effect=fake_to_thread),
        patch("app.services.chatgpt.httpx.AsyncClient", return_value=_FakeAsyncClient()),
    ):
        token_payload = await OAuthManager().login()

    assert token_payload["access_token"] == "access-token"
    assert token_payload["refresh_token"] == "refresh-token"
    assert to_thread_calls == [fake_server.handle_request]
