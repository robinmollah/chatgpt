from unittest.mock import AsyncMock, patch

import pytest

from app.services.crypto import CryptoService


@pytest.mark.asyncio
async def test_rate_limited_rest_call_logs_binance_call_lifecycle():
    service = CryptoService()
    fetcher = AsyncMock(return_value={"ok": True})

    with (
        patch.object(service, "_throttle_rest_request", new=AsyncMock()),
        patch("app.services.crypto.logger.info") as info_log,
    ):
        result = await service._rate_limited_rest_call(
            cache_key="test_op",
            fetcher=fetcher,
            cache_ttl_ms=0,
            operation="test_operation",
        )

    assert result == {"ok": True}
    fetcher.assert_awaited_once()

    log_messages = [call.args[0] for call in info_log.call_args_list]
    assert any("[BINANCE][REST] call.start operation=test_operation" in msg for msg in log_messages)
    assert any("[BINANCE][REST] call.success operation=test_operation" in msg for msg in log_messages)
