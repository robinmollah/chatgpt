from datetime import datetime
from typing import Any, Dict, List

from app.services.crypto import crypto_service

GET_POSITION_HISTORY_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "name": "get_position_history_data",
    "description": "Fetch recent realized PNL position history from Binance Futures.",
    "parameters": {
        "type": "object",
        "properties": {
            "limit": {
                "type": ["integer", "null"],
                "description": "Maximum number of history rows to fetch (1-100).",
            }
        },
        "required": ["limit"],
        "additionalProperties": False,
    },
    "strict": True,
}

GET_SPOT_TRADE_HISTORY_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "name": "get_spot_trade_history_data",
    "description": "Fetch buy/sell spot trade history for a specific symbol (spot mode only).",
    "parameters": {
        "type": "object",
        "properties": {
            "symbol": {
                "type": "string",
                "description": "Spot trading pair symbol, e.g. BTC/USDT.",
            },
            "limit": {
                "type": ["integer", "null"],
                "description": "Maximum number of trades to fetch (1-100).",
            },
        },
        "required": ["symbol", "limit"],
        "additionalProperties": False,
    },
    "strict": True,
}


def _normalize_limit(limit: int | None) -> int:
    if limit in (None, 0):
        return 10
    return max(1, min(100, int(limit)))


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


async def get_position_history_data(limit: int | None = 10) -> Dict[str, Any]:
    normalized_limit = _normalize_limit(limit)
    rows = await crypto_service.get_position_history(limit=normalized_limit)

    trades: List[Dict[str, Any]] = []
    for row in rows:
        timestamp_ms = _to_int(row.get("time"))
        timestamp_iso = (
            datetime.fromtimestamp(timestamp_ms / 1000).isoformat() if timestamp_ms > 0 else None
        )
        trades.append(
            {
                "symbol": row.get("symbol"),
                "income_type": row.get("incomeType"),
                "income": _to_float(row.get("income")),
                "asset": row.get("asset"),
                "info": row.get("info"),
                "trade_id": row.get("tradeId"),
                "timestamp_ms": timestamp_ms,
                "timestamp": timestamp_iso,
            }
        )

    total_realized_pnl = sum(trade["income"] for trade in trades)
    return {
        "limit": normalized_limit,
        "count": len(trades),
        "total_realized_pnl": total_realized_pnl,
        "trades": trades,
        "source": "binance",
    }


async def get_spot_trade_history_data(symbol: str, limit: int | None = 20) -> Dict[str, Any]:
    normalized_limit = _normalize_limit(limit if limit is not None else 20)
    trades = await crypto_service.get_spot_trade_history(symbol=symbol, limit=normalized_limit)

    buy_count = sum(1 for trade in trades if trade.get("side") == "buy")
    sell_count = sum(1 for trade in trades if trade.get("side") == "sell")
    buy_cost = sum(_to_float(trade.get("cost")) for trade in trades if trade.get("side") == "buy")
    sell_cost = sum(_to_float(trade.get("cost")) for trade in trades if trade.get("side") == "sell")

    return {
        "symbol": trades[0]["symbol"] if trades else symbol,
        "limit": normalized_limit,
        "count": len(trades),
        "buy_count": buy_count,
        "sell_count": sell_count,
        "buy_notional": buy_cost,
        "sell_notional": sell_cost,
        "trades": trades,
        "source": "binance",
    }
