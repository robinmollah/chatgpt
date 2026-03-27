from typing import Any, Dict, List

from app.services.crypto import crypto_service

GET_MARKET_DATA_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "name": "get_market_data",
    "description": "Fetch live market data like the current price for a symbol.",
    "parameters": {
        "type": "object",
        "properties": {
            "symbol": {
                "type": "string",
                "description": "Trading pair symbol, e.g. BTC/USDT.",
            }
        },
        "required": ["symbol"],
        "additionalProperties": False,
    },
    "strict": True,
}


def normalize_symbol(symbol: str) -> str:
    normalized = symbol.strip().upper()
    if "/" in normalized:
        return normalized

    quote_assets = ("USDT", "USDC", "BUSD")
    for quote in quote_assets:
        if normalized.endswith(quote) and len(normalized) > len(quote):
            base = normalized[: -len(quote)]
            return f"{base}/{quote}"

    return normalized


def _canonical_symbol(symbol: str) -> str:
    return symbol.upper().split(":")[0]


def _symbol_candidates(normalized_symbol: str) -> List[str]:
    candidates: List[str] = [normalized_symbol]
    if "/" in normalized_symbol:
        base, quote = normalized_symbol.split("/", 1)
        if ":" not in normalized_symbol:
            candidates.append(f"{base}/{quote}:{quote}")
        for extra_quote in ("USDT", "USDC", "BUSD"):
            candidate = f"{base}/{quote}:{extra_quote}"
            if candidate not in candidates:
                candidates.append(candidate)
    return candidates


def _extract_price_by_symbol(tickers: Dict[str, float], target_symbol: str) -> float | None:
    # Exact match first
    if target_symbol in tickers:
        return tickers[target_symbol]

    target_canonical = _canonical_symbol(target_symbol)
    for symbol, price in tickers.items():
        if _canonical_symbol(symbol) == target_canonical:
            return price
    return None


async def get_market_data(symbol: str) -> Dict[str, Any]:
    normalized_symbol = normalize_symbol(symbol)
    price = None

    for candidate in _symbol_candidates(normalized_symbol):
        tickers = await crypto_service.get_tickers([candidate])
        price = _extract_price_by_symbol(tickers, normalized_symbol)
        if price is not None:
            break

    # Fallback: some Binance futures environments may ignore provided symbol filters.
    if price is None:
        all_tickers = await crypto_service.get_tickers()
        price = _extract_price_by_symbol(all_tickers, normalized_symbol)

    if price is None:
        raise ValueError(f"No live price found for symbol: {normalized_symbol}")

    return {
        "symbol": normalized_symbol,
        "price": price,
        "source": "binance",
    }
