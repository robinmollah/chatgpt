import base64
import json
import time
from unittest.mock import AsyncMock, patch

import pytest

from app.services.chatgpt import ChatGPTService


def _make_jwt(exp: int) -> str:
    header = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).decode().rstrip("=")
    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp, "account_id": "acct_123"}).encode()).decode().rstrip("=")
    return f"{header}.{payload}.sig"


@pytest.mark.asyncio
async def test_get_authenticated_client_reuses_valid_access_token():
    service = ChatGPTService()
    auth = {
        "openai-codex": {
            "type": "oauth",
            "access_token": _make_jwt(int(time.time()) + 3600),
            "refresh_token": "r1",
        }
    }

    with (
        patch.object(service.oauth_manager, "refresh_token", new_callable=AsyncMock) as refresh_mock,
        patch.object(service.oauth_manager, "login", new_callable=AsyncMock) as login_mock,
    ):
        token = await service.get_authenticated_client(auth)

    assert token == auth["openai-codex"]["access_token"]
    refresh_mock.assert_not_called()
    login_mock.assert_not_called()


@pytest.mark.asyncio
async def test_load_auth_prefers_redis():
    service = ChatGPTService()
    redis_auth = {"openai-codex": {"type": "oauth", "access_token": "access", "refresh_token": "refresh"}}

    with patch("app.services.chatgpt.redis_client.get", new=AsyncMock(return_value=json.dumps(redis_auth))):
        loaded = await service._load_auth()

    assert loaded == redis_auth


@pytest.mark.asyncio
async def test_save_auth_writes_to_redis():
    service = ChatGPTService()
    auth = {"openai-codex": {"type": "oauth", "access_token": "access", "refresh_token": "refresh"}}

    with patch("app.services.chatgpt.redis_client.set", new=AsyncMock()) as redis_set_mock:
        await service._save_auth(auth)

    redis_set_mock.assert_awaited_once()
