from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

import pytest

from app.bot.alert_worker import (
    _build_alert_message,
    _fetch_prices_for_symbols,
    _fetch_total_unrealized_pnl,
    _is_alert_triggered,
    _process_active_alerts,
)
from app.models.alert import Alert


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _FakeSession:
    def __init__(self, rows):
        self.rows = rows
        self.committed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def execute(self, _statement):
        return _FakeResult(self.rows)

    async def commit(self):
        self.committed = True


@pytest.mark.asyncio
async def test_fetch_prices_for_symbols_falls_back_to_rest():
    with patch(
        "app.bot.alert_worker.crypto_service.watch_live_prices",
        new=AsyncMock(side_effect=RuntimeError("ws down")),
    ), patch(
        "app.bot.alert_worker.crypto_service.get_tickers",
        new=AsyncMock(return_value={"BTC/USDT": 123.45}),
    ):
        prices = await _fetch_prices_for_symbols(["BTC/USDT"])

    assert prices == {"BTC/USDT": 123.45}


@pytest.mark.asyncio
async def test_fetch_prices_for_symbols_includes_pnl_value():
    with patch(
        "app.bot.alert_worker.crypto_service.watch_live_prices",
        new=AsyncMock(return_value={"BTC/USDT": 123.45}),
    ), patch(
        "app.bot.alert_worker.crypto_service.get_positions",
        new=AsyncMock(return_value=[SimpleNamespace(unrealizedPnl=1.2), SimpleNamespace(unrealizedPnl=-0.4)]),
    ):
        prices = await _fetch_prices_for_symbols(["BTC/USDT", "PNL"])

    assert prices["BTC/USDT"] == 123.45
    assert prices["PNL"] == pytest.approx(0.8)


@pytest.mark.asyncio
async def test_fetch_total_unrealized_pnl_sums_positions():
    with patch(
        "app.bot.alert_worker.crypto_service.get_positions",
        new=AsyncMock(return_value=[SimpleNamespace(unrealizedPnl=0.5), SimpleNamespace(unrealizedPnl=-0.8)]),
    ):
        total = await _fetch_total_unrealized_pnl()

    assert total == pytest.approx(-0.3)


@pytest.mark.asyncio
async def test_process_active_alerts_triggers_once_and_marks_state():
    alert = Alert(
        id=1,
        symbol="BTC/USDT",
        condition=">=",
        price=100.0,
        description="breakout",
        is_active=True,
        is_triggered=False,
    )
    fake_session = _FakeSession([alert])
    bot = AsyncMock()

    with patch("app.bot.alert_worker.SessionLocal", return_value=fake_session), \
         patch("app.bot.alert_worker.settings") as mock_settings:
        mock_settings.TELEGRAM_CHAT_IDS = ["12345"]

        triggered = await _process_active_alerts(bot, [alert], {"BTC/USDT": 101.0})

    assert triggered == 1
    bot.send_message.assert_awaited_once()
    assert alert.is_triggered is True
    assert alert.is_active is False
    assert alert.triggered_at is not None
    assert fake_session.committed is True


@pytest.mark.asyncio
async def test_process_active_alerts_triggers_pnl_alert():
    alert = Alert(
        id=11,
        symbol="PNL",
        condition="<=",
        price=-0.1,
        description="max loss",
        is_active=True,
        is_triggered=False,
    )
    fake_session = _FakeSession([alert])
    bot = AsyncMock()

    with patch("app.bot.alert_worker.SessionLocal", return_value=fake_session), \
         patch("app.bot.alert_worker.settings") as mock_settings:
        mock_settings.TELEGRAM_CHAT_IDS = ["12345"]
        triggered = await _process_active_alerts(bot, [alert], {"PNL": -0.2})

    assert triggered == 1
    bot.send_message.assert_awaited_once()
    sent_message = bot.send_message.await_args.args[1]
    assert "PNL ALERT TRIGGERED" in sent_message
    assert "Current PNL" in sent_message


def test_is_alert_triggered_covers_all_conditions():
    alert_gt = Alert(symbol="BTC/USDT", condition=">", price=100.0)
    alert_lt = Alert(symbol="BTC/USDT", condition="<", price=100.0)
    alert_gte = Alert(symbol="BTC/USDT", condition=">=", price=100.0)
    alert_lte = Alert(symbol="BTC/USDT", condition="<=", price=100.0)

    assert _is_alert_triggered(alert_gt, 101.0) is True
    assert _is_alert_triggered(alert_lt, 99.0) is True
    assert _is_alert_triggered(alert_gte, 100.0) is True
    assert _is_alert_triggered(alert_lte, 100.0) is True
    assert _is_alert_triggered(alert_gt, 99.0) is False


def test_build_alert_message_includes_description():
    alert = Alert(symbol="BTC/USDT", condition=">", price=100.0, description="breakout")

    message = _build_alert_message(alert, 101.5)

    assert "PRICE ALERT TRIGGERED" in message
    assert "BTC/USDT" in message
    assert "breakout" in message
    assert "101.5" in message


def test_build_alert_message_for_pnl_alert():
    alert = Alert(symbol="PNL", condition="<=", price=-0.1, description="guard")

    message = _build_alert_message(alert, -0.2)

    assert "PNL ALERT TRIGGERED" in message
    assert "TOTAL PNL" in message
    assert "Current PNL" in message
