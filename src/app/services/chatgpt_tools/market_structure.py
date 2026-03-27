from typing import Any, Dict, List

from app.services.crypto import crypto_service

GET_CANDLE_DATA_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "name": "get_candle_data",
    "description": "Fetch OHLCV candle data for a symbol and timeframe.",
    "parameters": {
        "type": "object",
        "properties": {
            "symbol": {"type": "string", "description": "Trading pair symbol, e.g. BTC/USDT."},
            "timeframe": {"type": "string", "description": "Candlestick timeframe, e.g. 1m, 5m, 1h, 4h."},
            "limit": {"type": "integer", "description": "Number of candles to fetch."},
        },
        "required": ["symbol", "timeframe", "limit"],
        "additionalProperties": False,
    },
    "strict": True,
}

GET_FUNDING_RATE_DATA_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "name": "get_funding_rate_data",
    "description": "Fetch current funding rate data for a futures symbol.",
    "parameters": {
        "type": "object",
        "properties": {
            "symbol": {"type": "string", "description": "Futures trading pair symbol, e.g. BTC/USDT."},
        },
        "required": ["symbol"],
        "additionalProperties": False,
    },
    "strict": True,
}

GET_OPEN_INTEREST_DATA_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "name": "get_open_interest_data",
    "description": "Fetch open interest data for a futures symbol.",
    "parameters": {
        "type": "object",
        "properties": {
            "symbol": {"type": "string", "description": "Futures trading pair symbol, e.g. BTC/USDT."},
        },
        "required": ["symbol"],
        "additionalProperties": False,
    },
    "strict": True,
}

GET_ORDER_BOOK_DATA_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "name": "get_order_book_data",
    "description": "Fetch current order book bids and asks for a symbol.",
    "parameters": {
        "type": "object",
        "properties": {
            "symbol": {"type": "string", "description": "Trading pair symbol, e.g. BTC/USDT."},
            "limit": {"type": "integer", "description": "Depth entries per side to fetch (5-100)."},
        },
        "required": ["symbol", "limit"],
        "additionalProperties": False,
    },
    "strict": True,
}


async def get_candle_data(symbol: str, timeframe: str, limit: int) -> Dict[str, Any]:
    candles = await crypto_service.get_ohlcv(symbol, timeframe, limit)
    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "limit": limit,
        "candles": [c.model_dump() for c in candles],
    }


async def get_funding_rate_data(symbol: str) -> Dict[str, Any]:
    return await crypto_service.get_funding_rate(symbol)


async def get_open_interest_data(symbol: str) -> Dict[str, Any]:
    return await crypto_service.get_open_interest(symbol)


async def get_order_book_data(symbol: str, limit: int) -> Dict[str, Any]:
    return await crypto_service.get_order_book(symbol, limit)


MARKET_STRUCTURE_SCHEMAS: List[Dict[str, Any]] = [
    GET_CANDLE_DATA_SCHEMA,
    GET_FUNDING_RATE_DATA_SCHEMA,
    GET_OPEN_INTEREST_DATA_SCHEMA,
    GET_ORDER_BOOK_DATA_SCHEMA,
]
