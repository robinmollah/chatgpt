from unittest.mock import AsyncMock, patch

import pytest

from app.bot.main import cmd_alerts
from app.models.alert import Alert


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def first(self):
        return self._rows[0] if self._rows else None


class _FakeSession:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.committed = False
        self.deleted = []
        self.added = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def execute(self, _statement):
        return _FakeResult(self.rows)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.committed = True

    async def refresh(self, _obj):
        return None

    async def delete(self, obj):
        self.deleted.append(obj)


@pytest.mark.asyncio
async def test_alerts_list_shows_help_when_empty():
    message = AsyncMock()
    message.text = "/alerts"
    message.from_user.id = 123

    with patch("app.bot.main.settings") as mock_settings, patch("app.bot.main.bot", None):
        mock_settings.TELEGRAM_CHAT_IDS = ["123"]
        with patch("app.bot.main.SessionLocal", return_value=_FakeSession()):
            await cmd_alerts(message)

    message.answer.assert_awaited()
    assert "Manage alerts" in message.answer.await_args.args[0]


@pytest.mark.asyncio
async def test_alerts_add_creates_alert():
    message = AsyncMock()
    message.text = "/alerts add BTC/USDT >= 70000 breakout"
    message.from_user.id = 123

    fake_session = _FakeSession()
    with patch("app.bot.main.settings") as mock_settings:
        mock_settings.TELEGRAM_CHAT_IDS = ["123"]
        with patch("app.bot.main.SessionLocal", return_value=fake_session):
            await cmd_alerts(message)

    message.answer.assert_awaited()
    assert fake_session.committed is True
    assert len(fake_session.added) == 1
    alert = fake_session.added[0]
    assert alert.symbol == "BTC/USDT"
    assert alert.condition == ">="
    assert alert.price == 70000.0


@pytest.mark.asyncio
async def test_alerts_add_pnl_creates_normalized_pnl_alert():
    message = AsyncMock()
    message.text = "/alerts add pnl <= -0.1 max loss"
    message.from_user.id = 123

    fake_session = _FakeSession()
    with patch("app.bot.main.settings") as mock_settings:
        mock_settings.TELEGRAM_CHAT_IDS = ["123"]
        with patch("app.bot.main.SessionLocal", return_value=fake_session):
            await cmd_alerts(message)

    message.answer.assert_awaited()
    assert fake_session.committed is True
    alert = fake_session.added[0]
    assert alert.symbol == "PNL"
    assert alert.condition == "<="
    assert alert.price == -0.1


@pytest.mark.asyncio
async def test_alerts_enable_updates_state():
    alert = Alert(id=1, symbol="BTC/USDT", condition=">", price=70000.0, is_active=False, is_triggered=True)
    message = AsyncMock()
    message.text = "/alerts enable 1"
    message.from_user.id = 123

    fake_session = _FakeSession([alert])
    with patch("app.bot.main.settings") as mock_settings:
        mock_settings.TELEGRAM_CHAT_IDS = ["123"]
        with patch("app.bot.main.SessionLocal", return_value=fake_session):
            await cmd_alerts(message)

    message.answer.assert_awaited()
    assert fake_session.committed is True
    assert alert.is_active is True
    assert alert.is_triggered is False


@pytest.mark.asyncio
async def test_alerts_delete_removes_alert():
    alert = Alert(id=2, symbol="ETH/USDT", condition="<", price=3000.0)
    message = AsyncMock()
    message.text = "/alerts delete 2"
    message.from_user.id = 123

    fake_session = _FakeSession([alert])
    with patch("app.bot.main.settings") as mock_settings:
        mock_settings.TELEGRAM_CHAT_IDS = ["123"]
        with patch("app.bot.main.SessionLocal", return_value=fake_session):
            await cmd_alerts(message)

    message.answer.assert_awaited()
    assert fake_session.committed is True
    assert fake_session.deleted == [alert]
