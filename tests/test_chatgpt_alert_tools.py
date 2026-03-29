from unittest.mock import AsyncMock, patch

import pytest

from app.models.alert import Alert
from app.schemas.candle import Candle
from app.services.chatgpt import chatgpt_service


def _is_object_schema(schema):
    schema_type = schema.get("type")
    if isinstance(schema_type, str):
        return schema_type == "object"
    if isinstance(schema_type, list):
        return "object" in schema_type
    return False


def _assert_strict_object_schema(schema, context):
    assert _is_object_schema(schema), f"{context}: expected object schema"
    assert schema.get("additionalProperties") is False, f"{context}: additionalProperties must be false"

    properties = schema.get("properties")
    assert isinstance(properties, dict), f"{context}: properties must be an object"

    required = schema.get("required")
    assert isinstance(required, list), f"{context}: required must be an array"

    missing = sorted(set(properties.keys()) - set(required))
    extra = sorted(set(required) - set(properties.keys()))
    assert not missing, f"{context}: missing required keys for properties: {missing}"
    assert not extra, f"{context}: required contains unknown keys: {extra}"

    for key, child_schema in properties.items():
        if isinstance(child_schema, dict) and _is_object_schema(child_schema):
            _assert_strict_object_schema(child_schema, f"{context}.{key}")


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
async def test_manage_alerts_list_returns_serialized_alerts():
    alert = Alert(id=1, symbol="BTC/USDT", condition=">", price=70000.0, is_active=True, is_triggered=False)

    with patch("app.services.chatgpt_tools.manage_alerts.SessionLocal", return_value=_FakeSession([alert])):
        result = await chatgpt_service._manage_alerts({"action": "list", "limit": 10})

    assert result["status"] == "ok"
    assert result["action"] == "list"
    assert result["count"] == 1
    assert result["alerts"][0]["symbol"] == "BTC/USDT"


@pytest.mark.asyncio
async def test_manage_alerts_add_creates_alert():
    fake_session = _FakeSession()

    with patch("app.services.chatgpt_tools.manage_alerts.SessionLocal", return_value=fake_session):
        result = await chatgpt_service._manage_alerts(
            {
                "action": "add",
                "symbol": "eth/usdt",
                "condition": "<=",
                "price": 3000,
                "description": "test setup",
            }
        )

    assert result["status"] == "created"
    assert fake_session.committed is True
    assert len(fake_session.added) == 1
    alert = fake_session.added[0]
    assert alert.symbol == "ETH/USDT"
    assert alert.condition == "<="
    assert alert.price == 3000.0


@pytest.mark.asyncio
async def test_manage_alerts_add_normalizes_pnl_symbol():
    fake_session = _FakeSession()

    with patch("app.services.chatgpt_tools.manage_alerts.SessionLocal", return_value=fake_session):
        result = await chatgpt_service._manage_alerts(
            {
                "action": "add",
                "symbol": "total_pnl",
                "condition": "<=",
                "price": -0.1,
                "description": "max loss",
            }
        )

    assert result["status"] == "created"
    alert = fake_session.added[0]
    assert alert.symbol == "PNL"
    assert alert.price == -0.1


@pytest.mark.asyncio
async def test_manage_alerts_enable_updates_alert():
    alert = Alert(id=2, symbol="ETH/USDT", condition="<", price=3000.0, is_active=False, is_triggered=True)
    fake_session = _FakeSession([alert])

    with patch("app.services.chatgpt_tools.manage_alerts.SessionLocal", return_value=fake_session):
        result = await chatgpt_service._manage_alerts({"action": "enable", "id": 2})

    assert result["status"] == "updated"
    assert alert.is_active is True
    assert alert.is_triggered is False
    assert alert.triggered_at is None


@pytest.mark.asyncio
async def test_manage_alerts_delete_removes_alert():
    alert = Alert(id=3, symbol="SOL/USDT", condition=">", price=200.0)
    fake_session = _FakeSession([alert])

    with patch("app.services.chatgpt_tools.manage_alerts.SessionLocal", return_value=fake_session):
        result = await chatgpt_service._manage_alerts({"action": "delete", "id": 3})

    assert result["status"] == "deleted"
    assert "Deleted alert #3" in result["summary"]
    assert fake_session.deleted == [alert]
    assert fake_session.committed is True


@pytest.mark.asyncio
async def test_manage_alerts_edit_updates_alert():
    alert = Alert(id=4, symbol="SOL/USDT", condition=">", price=200.0, description="old", is_active=True)
    fake_session = _FakeSession([alert])

    with patch("app.services.chatgpt_tools.manage_alerts.SessionLocal", return_value=fake_session):
        result = await chatgpt_service._manage_alerts(
            {
                "action": "edit",
                "id": 4,
                "updates": {
                    "symbol": "ada/usdt",
                    "condition": "<=",
                    "price": 0.45,
                    "description": "new note",
                    "is_active": False,
                },
            }
        )

    assert result["status"] == "updated"
    assert "Updated alert #4 ADA/USDT <= 0.45" in result["summary"]
    assert alert.symbol == "ADA/USDT"
    assert alert.condition == "<="
    assert alert.price == 0.45
    assert alert.description == "new note"
    assert alert.is_active is False


@pytest.mark.asyncio
async def test_manage_alerts_list_includes_summary():
    alert = Alert(id=5, symbol="BTC/USDT", condition=">", price=70000.0, is_active=True, is_triggered=False)

    with patch("app.services.chatgpt_tools.manage_alerts.SessionLocal", return_value=_FakeSession([alert])):
        result = await chatgpt_service._manage_alerts({"action": "list", "limit": 10})

    assert result["status"] == "ok"
    assert "Found 1 alert(s)" in result["summary"]


@pytest.mark.asyncio
async def test_manage_alerts_list_accepts_null_limit():
    alert = Alert(id=6, symbol="ETH/USDT", condition="<", price=3000.0, is_active=True, is_triggered=False)

    with patch("app.services.chatgpt_tools.manage_alerts.SessionLocal", return_value=_FakeSession([alert])):
        result = await chatgpt_service._manage_alerts({"action": "list", "limit": None})

    assert result["status"] == "ok"
    assert result["count"] == 1


@pytest.mark.asyncio
async def test_get_market_data_returns_live_price():
    with patch(
        "app.services.chatgpt_tools.market_data.crypto_service.get_tickers",
        new=AsyncMock(return_value={"BTC/USDT": 70000.5}),
    ):
        result = await chatgpt_service._call_function("get_market_data", {"symbol": "BTCUSDT"})

    assert result["symbol"] == "BTC/USDT"
    assert result["price"] == 70000.5
    assert result["source"] == "binance"


@pytest.mark.asyncio
async def test_get_market_data_handles_futures_symbol_suffix():
    with patch(
        "app.services.chatgpt_tools.market_data.crypto_service.get_tickers",
        new=AsyncMock(return_value={"BTC/USDT:USDT": 70123.4}),
    ):
        result = await chatgpt_service._call_function("get_market_data", {"symbol": "BTC/USDT"})

    assert result["symbol"] == "BTC/USDT"
    assert result["price"] == 70123.4


@pytest.mark.asyncio
async def test_get_market_data_falls_back_to_all_tickers():
    async def _mock_get_tickers(symbols=None):
        if symbols:
            return {}
        return {"BTC/USDT:USDT": 70222.2}

    get_tickers_mock = AsyncMock(side_effect=_mock_get_tickers)
    with patch("app.services.chatgpt_tools.market_data.crypto_service.get_tickers", new=get_tickers_mock):
        result = await chatgpt_service._call_function("get_market_data", {"symbol": "BTC/USDT"})

    assert result["symbol"] == "BTC/USDT"
    assert result["price"] == 70222.2


@pytest.mark.asyncio
async def test_get_position_history_data_tool():
    payload = [
        {
            "symbol": "BTCUSDT",
            "incomeType": "REALIZED_PNL",
            "income": "-0.12",
            "asset": "USDT",
            "info": "CLOSED",
            "tradeId": "123",
            "time": 1700000000000,
        },
        {
            "symbol": "ETHUSDT",
            "incomeType": "REALIZED_PNL",
            "income": "0.22",
            "asset": "USDT",
            "info": "CLOSED",
            "tradeId": "124",
            "time": 1700000001000,
        },
    ]
    with patch(
        "app.services.chatgpt_tools.position_history.crypto_service.get_position_history",
        new=AsyncMock(return_value=payload),
    ):
        result = await chatgpt_service._call_function("get_position_history_data", {"limit": 20})

    assert result["limit"] == 20
    assert result["count"] == 2
    assert result["total_realized_pnl"] == pytest.approx(0.10)
    assert result["trades"][0]["symbol"] == "BTCUSDT"
    assert result["trades"][0]["income"] == -0.12
    assert result["source"] == "binance"


@pytest.mark.asyncio
async def test_get_spot_trade_history_data_tool():
    payload = [
        {
            "id": "1",
            "symbol": "BTC/USDT",
            "side": "buy",
            "amount": 0.01,
            "price": 70000.0,
            "cost": 700.0,
            "fee_cost": 0.7,
            "fee_currency": "USDT",
            "timestamp": 1700000000000,
            "datetime": "2023-01-01T00:00:00Z",
        },
        {
            "id": "2",
            "symbol": "BTC/USDT",
            "side": "sell",
            "amount": 0.01,
            "price": 71000.0,
            "cost": 710.0,
            "fee_cost": 0.71,
            "fee_currency": "USDT",
            "timestamp": 1700000001000,
            "datetime": "2023-01-01T00:01:00Z",
        },
    ]
    with patch(
        "app.services.chatgpt_tools.position_history.crypto_service.get_spot_trade_history",
        new=AsyncMock(return_value=payload),
    ):
        result = await chatgpt_service._call_function(
            "get_spot_trade_history_data",
            {"symbol": "BTC/USDT", "limit": 20},
        )

    assert result["symbol"] == "BTC/USDT"
    assert result["count"] == 2
    assert result["buy_count"] == 1
    assert result["sell_count"] == 1
    assert result["buy_notional"] == 700.0
    assert result["sell_notional"] == 710.0
    assert result["source"] == "binance"


@pytest.mark.asyncio
async def test_get_candle_data_tool_returns_candles():
    candles = [
        Candle(timestamp=1, open=10.0, high=12.0, low=9.0, close=11.0, volume=100.0),
        Candle(timestamp=2, open=11.0, high=13.0, low=10.0, close=12.0, volume=120.0),
    ]
    with patch(
        "app.services.chatgpt_tools.market_structure.crypto_service.get_ohlcv",
        new=AsyncMock(return_value=candles),
    ):
        result = await chatgpt_service._call_function(
            "get_candle_data",
            {"symbol": "BTC/USDT", "timeframe": "1h", "limit": 2},
        )

    assert result["symbol"] == "BTC/USDT"
    assert result["timeframe"] == "1h"
    assert result["limit"] == 2
    assert len(result["candles"]) == 2
    assert result["candles"][0]["close"] == 11.0


@pytest.mark.asyncio
async def test_get_funding_rate_data_tool():
    payload = {"symbol": "BTC/USDT", "fundingRate": 0.0001}
    with patch(
        "app.services.chatgpt_tools.market_structure.crypto_service.get_funding_rate",
        new=AsyncMock(return_value=payload),
    ):
        result = await chatgpt_service._call_function("get_funding_rate_data", {"symbol": "BTC/USDT"})

    assert result == payload


@pytest.mark.asyncio
async def test_get_open_interest_data_tool():
    payload = {"symbol": "BTC/USDT", "openInterestAmount": 1234.5}
    with patch(
        "app.services.chatgpt_tools.market_structure.crypto_service.get_open_interest",
        new=AsyncMock(return_value=payload),
    ):
        result = await chatgpt_service._call_function("get_open_interest_data", {"symbol": "BTC/USDT"})

    assert result == payload


@pytest.mark.asyncio
async def test_get_order_book_data_tool():
    payload = {
        "symbol": "BTC/USDT",
        "limit": 10,
        "bids": [[100.0, 1.0]],
        "asks": [[101.0, 1.2]],
    }
    with patch(
        "app.services.chatgpt_tools.market_structure.crypto_service.get_order_book",
        new=AsyncMock(return_value=payload),
    ):
        result = await chatgpt_service._call_function("get_order_book_data", {"symbol": "BTC/USDT", "limit": 10})

    assert result == payload


def test_manage_alerts_update_schema_is_strict():
    manage_alerts = next(tool for tool in chatgpt_service._get_tools() if tool["name"] == "manage_alerts")
    parameters = manage_alerts["parameters"]
    updates = manage_alerts["parameters"]["properties"]["updates"]

    assert set(parameters["required"]) == {
        "action",
        "id",
        "symbol",
        "condition",
        "price",
        "description",
        "updates",
        "limit",
    }
    assert set(updates["required"]) == {"symbol", "condition", "price", "description", "is_active"}
    assert updates["properties"]["symbol"]["type"] == ["string", "null"]
    assert updates["properties"]["price"]["type"] == ["number", "null"]


def test_all_chatgpt_tool_schemas_are_strict_and_complete():
    tools = chatgpt_service._get_tools()
    assert tools, "Expected at least one tool schema."

    for tool in tools:
        assert tool.get("type") == "function", f"{tool.get('name')}: type must be function"
        assert tool.get("strict") is True, f"{tool.get('name')}: strict must be true"
        _assert_strict_object_schema(tool["parameters"], f"{tool.get('name')}.parameters")
