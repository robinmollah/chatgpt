from typing import Any, Dict, List

from app.services.chatgpt_tools.add_numbers import ADD_NUMBERS_SCHEMA, add_numbers
from app.services.chatgpt_tools.manage_alerts import MANAGE_ALERTS_SCHEMA, manage_alerts
from app.services.chatgpt_tools.market_data import GET_MARKET_DATA_SCHEMA, get_market_data
from app.services.chatgpt_tools.market_structure import (
    MARKET_STRUCTURE_SCHEMAS,
    get_candle_data,
    get_funding_rate_data,
    get_open_interest_data,
    get_order_book_data,
)
from app.services.chatgpt_tools.position_history import (
    GET_POSITION_HISTORY_SCHEMA,
    GET_SPOT_TRADE_HISTORY_SCHEMA,
    get_position_history_data,
    get_spot_trade_history_data,
)
from app.services.chatgpt_tools.telegram import SEND_TELEGRAM_MESSAGE_SCHEMA, send_telegram_message

TOOL_SCHEMAS: List[Dict[str, Any]] = [
    ADD_NUMBERS_SCHEMA,
    MANAGE_ALERTS_SCHEMA,
    GET_MARKET_DATA_SCHEMA,
    GET_POSITION_HISTORY_SCHEMA,
    GET_SPOT_TRADE_HISTORY_SCHEMA,
    *MARKET_STRUCTURE_SCHEMAS,
    SEND_TELEGRAM_MESSAGE_SCHEMA,
]


def get_tool_schemas() -> List[Dict[str, Any]]:
    return TOOL_SCHEMAS


async def execute_tool(name: str, args: Dict[str, Any]) -> Any:
    if name == "add_numbers":
        return add_numbers(args["a"], args["b"])
    if name == "manage_alerts":
        return await manage_alerts(args)
    if name == "get_market_data":
        return await get_market_data(args["symbol"])
    if name == "get_position_history_data":
        return await get_position_history_data(args.get("limit"))
    if name == "get_spot_trade_history_data":
        return await get_spot_trade_history_data(args["symbol"], args.get("limit"))
    if name == "get_candle_data":
        return await get_candle_data(args["symbol"], args["timeframe"], args["limit"])
    if name == "get_funding_rate_data":
        return await get_funding_rate_data(args["symbol"])
    if name == "get_open_interest_data":
        return await get_open_interest_data(args["symbol"])
    if name == "get_order_book_data":
        return await get_order_book_data(args["symbol"], args["limit"])
    if name == "send_telegram_message":
        return await send_telegram_message(args["message"])

    raise ValueError(f"Unknown tool: {name}")
