import asyncio
import copy
import json
import logging
import socket
import time
from datetime import date, datetime, timedelta
from typing import Any, Awaitable, Callable, Dict, List, Optional

# --- Fix 1: Docker IPv6 DNS Bug Fix for aiohttp / CCXT ---
# This forces all DNS lookups to use IPv4, preventing aiohttp from hanging
# when it asks the Docker DNS resolver for an IPv6 address.
_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    if family == 0:
        family = socket.AF_INET
    return _orig_getaddrinfo(host, port, family, type, proto, flags)


socket.getaddrinfo = _ipv4_getaddrinfo
# --------------------------------------------------

import ccxt.async_support as ccxt
import ccxt.pro as ccxt_pro
from sqlalchemy import select
from sqlalchemy.exc import ProgrammingError

from app.core.config import settings
from app.core.redis import redis_client
from app.db.session import SessionLocal
from app.models.daily_pnl_history import DailyPnlHistory
from app.schemas.balance import Balance
from app.schemas.candle import Candle
from app.schemas.order import Order
from app.schemas.position import Position

logger = logging.getLogger(__name__)


def safe_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


class CryptoService:
    def __init__(self, exchange_id: Optional[str] = None):
        self.market_mode = settings.BINANCE_MARKET_MODE
        self.exchange_id = exchange_id or self._exchange_id_for_mode(self.market_mode)
        # Singleton instance for CCXT REST
        self._exchange: Optional[ccxt.Exchange] = None
        # Singleton instance for CCXT WebSockets
        self._pro_exchange: Optional[ccxt_pro.Exchange] = None
        self._rest_rate_limit_lock = asyncio.Lock()
        self._last_rest_request_at = 0.0
        self._response_cache: Dict[str, tuple[float, Any]] = {}

    def _exchange_id_for_mode(self, mode: str) -> str:
        return "binance" if mode == "spot" else "binanceusdm"

    def _default_type_for_mode(self) -> str:
        return "spot" if self.market_mode == "spot" else "future"

    def _normalize_symbol(self, symbol: str) -> str:
        normalized = symbol.strip().upper()
        if "/" in normalized:
            return normalized
        for quote in ("USDT", "USDC", "BUSD", "BTC", "ETH", "BNB"):
            if normalized.endswith(quote) and len(normalized) > len(quote):
                return f"{normalized[: -len(quote)]}/{quote}"
        return normalized

    def _exchange_options(self) -> Dict[str, Any]:
        # Prevent CCXT Binance from calling sapi/v1/margin/allPairs during load_markets().
        # That endpoint is not needed for this app and may timeout in restricted networks.
        return {
            "defaultType": self._default_type_for_mode(),
            "adjustForTimeDifference": True,
            "recvWindow": 10000,
            "fetchCurrencies": False,
        }

    def is_spot_mode(self) -> bool:
        return self.market_mode == "spot"

    def is_futures_mode(self) -> bool:
        return self.market_mode == "futures"

    def get_market_mode(self) -> str:
        return self.market_mode

    async def set_market_mode(self, mode: str) -> None:
        normalized_mode = str(mode or "").strip().lower()
        if normalized_mode not in {"futures", "spot"}:
            raise ValueError("Mode must be one of: futures, spot.")

        if normalized_mode == self.market_mode:
            return

        await self.close()
        self.market_mode = normalized_mode
        self.exchange_id = self._exchange_id_for_mode(normalized_mode)
        self._response_cache.clear()
        settings.BINANCE_MARKET_MODE = normalized_mode

    def _require_futures_mode(self, feature_name: str) -> None:
        if self.is_spot_mode():
            raise ValueError(f"{feature_name} is available only in futures mode.")

    async def _log_binance_call(
        self,
        channel: str,
        operation: str,
        fetcher: Callable[[], Awaitable[Any]],
    ) -> Any:
        start = time.monotonic()
        logger.info(f"[BINANCE][{channel}] call.start operation={operation}")
        try:
            result = await fetcher()
            duration_ms = (time.monotonic() - start) * 1000
            logger.info(f"[BINANCE][{channel}] call.success operation={operation} duration_ms={duration_ms:.2f}")
            return result
        except Exception as e:
            duration_ms = (time.monotonic() - start) * 1000
            logger.error(
                f"[BINANCE][{channel}] call.error operation={operation} duration_ms={duration_ms:.2f} "
                f"error_type={type(e).__name__} error={e}"
            )
            raise

    async def _throttle_rest_request(self) -> None:
        min_interval = max(settings.BINANCE_REST_MIN_INTERVAL_MS, 0) / 1000
        if min_interval <= 0:
            return

        async with self._rest_rate_limit_lock:
            now = time.monotonic()
            wait_seconds = (self._last_rest_request_at + min_interval) - now
            if wait_seconds > 0:
                await asyncio.sleep(wait_seconds)
            self._last_rest_request_at = time.monotonic()

    def _get_cached_value(self, cache_key: str, cache_ttl_ms: int) -> Any:
        if cache_ttl_ms <= 0:
            return None

        cached_item = self._response_cache.get(cache_key)
        if cached_item is None:
            return None

        cached_at, cached_value = cached_item
        if (time.monotonic() - cached_at) * 1000 > cache_ttl_ms:
            self._response_cache.pop(cache_key, None)
            return None

        return copy.deepcopy(cached_value)

    def _set_cached_value(self, cache_key: str, value: Any, cache_ttl_ms: int) -> Any:
        copied_value = copy.deepcopy(value)
        if cache_ttl_ms > 0:
            self._response_cache[cache_key] = (time.monotonic(), copied_value)
        return copy.deepcopy(copied_value)

    async def _rate_limited_rest_call(
        self,
        cache_key: str,
        fetcher: Callable[[], Awaitable[Any]],
        cache_ttl_ms: Optional[int] = None,
        operation: Optional[str] = None,
    ) -> Any:
        ttl_ms = settings.BINANCE_SHORT_CACHE_TTL_MS if cache_ttl_ms is None else cache_ttl_ms
        cached_value = self._get_cached_value(cache_key, ttl_ms)
        if cached_value is not None:
            logger.info(f"[BINANCE][REST] cache.hit operation={operation or cache_key}")
            return cached_value

        await self._throttle_rest_request()
        result = await self._log_binance_call("REST", operation or cache_key, fetcher)
        return self._set_cached_value(cache_key, result, ttl_ms)

    def _is_missing_daily_pnl_table_error(self, error: Exception) -> bool:
        if not isinstance(error, ProgrammingError):
            return False

        error_text = str(error).lower()
        return "dailypnlhistory" in error_text and "does not exist" in error_text

    async def _get_exchange(self) -> ccxt.Exchange:
        # Returning a singleton instance is CRITICAL for enableRateLimit to work.
        # If we create a new instance per request, CCXT resets its rate limiter bucket to 0!
        if self._exchange is not None:
            return self._exchange

        if not settings.BINANCE_API_KEY or not settings.BINANCE_API_SECRET:
            logger.error("Missing BINANCE_API_KEY or BINANCE_API_SECRET in settings.")
            raise ValueError("Binance API Key and Secret are required for this action.")

        exchange_class = getattr(ccxt, self.exchange_id)

        self._exchange = exchange_class(
            {
                "apiKey": settings.BINANCE_API_KEY,
                "secret": settings.BINANCE_API_SECRET,
                "enableRateLimit": True,  # Now this actually works across requests
                "timeout": 30000,
                "options": self._exchange_options(),
            }
        )
        self._configure_demo_trading(self._exchange)
        return self._exchange

    async def _get_pro_exchange(self) -> ccxt_pro.Exchange:
        if self._pro_exchange is not None:
            return self._pro_exchange

        if not settings.BINANCE_API_KEY or not settings.BINANCE_API_SECRET:
            logger.error("Missing BINANCE_API_KEY or BINANCE_API_SECRET in settings.")
            raise ValueError("Binance API Key and Secret are required for this action.")

        exchange_class = getattr(ccxt_pro, self.exchange_id)

        self._pro_exchange = exchange_class(
            {
                "apiKey": settings.BINANCE_API_KEY,
                "secret": settings.BINANCE_API_SECRET,
                "enableRateLimit": True,
                "timeout": 30000,
                "options": self._exchange_options(),
            }
        )
        self._configure_demo_trading(self._pro_exchange)
        return self._pro_exchange

    def _configure_demo_trading(self, exchange: ccxt.Exchange | ccxt_pro.Exchange) -> None:
        if not settings.BINANCE_USE_TESTNET:
            return

        # Binance Futures now uses Demo Trading instead of the deprecated sandbox.
        if hasattr(exchange, "enable_demo_trading"):
            exchange.enable_demo_trading(True)
        else:
            exchange.set_sandbox_mode(True)

    async def close(self):
        if self._exchange is not None:
            await self._exchange.close()
            self._exchange = None
        if self._pro_exchange is not None:
            await self._pro_exchange.close()
            self._pro_exchange = None

    async def get_tickers(self, symbols: Optional[List[str]] = None) -> Dict[str, float]:
        """Fetch current market prices for the given symbols."""
        exchange = await self._get_exchange()
        try:
            normalized_symbols = sorted(symbols or [])

            async def fetch():
                tickers = await exchange.fetch_tickers(symbols)
                return {symbol: float(ticker["last"]) for symbol, ticker in tickers.items() if ticker.get("last")}

            return await self._rate_limited_rest_call(f"tickers:{normalized_symbols}", fetch)
        except ccxt.BaseError as e:
            logger.error(f"CCXT error fetching tickers: {type(e).__name__}: {str(e)}")
            raise e

    async def watch_live_prices(self, symbols: List[str]) -> Dict[str, float]:
        """Watch live ticker updates for the requested symbols via WebSocket."""
        if not symbols:
            return {}

        exchange = await self._get_pro_exchange()
        try:
            tickers = await self._log_binance_call(
                "WS",
                f"watch_tickers symbols={sorted(symbols)}",
                lambda: exchange.watch_tickers(symbols),
            )
            return {
                symbol: float(ticker["last"])
                for symbol, ticker in tickers.items()
                if ticker and ticker.get("last") is not None and symbol in symbols
            }
        except ccxt.BaseError as e:
            logger.error(f"CCXT error watching live prices: {type(e).__name__}: {str(e)}")
            raise e

    async def get_ohlcv(self, symbol: str, timeframe: str = "1h", limit: int = 100) -> List[Candle]:

        cache_key = f"candles:{self.exchange_id}:{symbol}:{timeframe}:{limit}"

        cached_data = await redis_client.get(cache_key)
        if cached_data:
            return [Candle(**c) for c in json.loads(cached_data)]

        exchange = await self._get_exchange()
        try:
            async def fetch():
                return await exchange.fetch_ohlcv(symbol, timeframe, limit=limit)

            ohlcv = await self._rate_limited_rest_call(
                cache_key,
                fetch,
                cache_ttl_ms=0,
                operation=f"fetch_ohlcv symbol={symbol} timeframe={timeframe} limit={limit}",
            )
            candles = [
                Candle(
                    timestamp=int(c[0]),
                    open=float(c[1]),
                    high=float(c[2]),
                    low=float(c[3]),
                    close=float(c[4]),
                    volume=float(c[5]),
                )
                for c in ohlcv
            ]
            await redis_client.setex(cache_key, settings.REDIS_TTL, json.dumps([c.model_dump() for c in candles]))
            return candles
        except ccxt.BaseError as e:
            logger.error(f"CCXT error fetching OHLCV: {type(e).__name__}: {str(e)}")
            raise e

    async def get_open_orders(self, symbol: str) -> List[Order]:
        if not symbol:
            raise ValueError("Symbol is required to fetch open orders.")

        exchange = await self._get_exchange()
        try:
            async def fetch():
                open_orders_raw = await exchange.fetch_open_orders(symbol)
                return [
                    Order(
                        id=str(o["id"]),
                        symbol=str(o["symbol"]),
                        type=str(o["type"]),
                        side=str(o["side"]),
                        price=safe_float(o.get("price")) or 0.0,
                        stopPrice=safe_float(o.get("stopPrice")),
                        amount=safe_float(o.get("amount")) or 0.0,
                        filled=safe_float(o.get("filled")) or 0.0,
                        remaining=safe_float(o.get("remaining")) or 0.0,
                        status=str(o["status"]),
                        timestamp=int(o["timestamp"]),
                    )
                    for o in open_orders_raw
                ]

            return await self._rate_limited_rest_call(f"open_orders:{symbol}", fetch)
        except ccxt.BaseError as e:
            logger.error(f"CCXT error fetching open orders: {type(e).__name__}: {str(e)}")
            raise e

    async def get_balance(self, asset: str = "USDT") -> Balance:
        exchange = await self._get_exchange()
        try:
            async def fetch():
                balance = await exchange.fetch_balance()
                asset_balance = balance.get(asset, {})
                return Balance(
                    asset=asset,
                    free=safe_float(asset_balance.get("free")) or 0.0,
                    used=safe_float(asset_balance.get("used")) or 0.0,
                    total=safe_float(asset_balance.get("total")) or 0.0,
                )

            return await self._rate_limited_rest_call(f"balance:{asset}", fetch)
        except ccxt.BaseError as e:
            logger.error(f"CCXT error fetching balance for {asset}: {type(e).__name__}: {str(e)}")
            raise e

    async def get_spot_balances(self, min_total: float = 0.0) -> List[Dict[str, float | str]]:
        exchange = await self._get_exchange()
        try:
            cache_key = f"spot_balances:{min_total}"

            async def fetch():
                balance = await exchange.fetch_balance()
                totals = balance.get("total", {})
                rows: List[Dict[str, float | str]] = []
                for asset, total in totals.items():
                    total_float = safe_float(total) or 0.0
                    if total_float <= min_total:
                        continue
                    rows.append(
                        {
                            "asset": str(asset),
                            "total": total_float,
                            "free": safe_float(balance.get("free", {}).get(asset)) or 0.0,
                            "used": safe_float(balance.get("used", {}).get(asset)) or 0.0,
                        }
                    )
                rows.sort(key=lambda row: float(row["total"]), reverse=True)
                return rows

            return await self._rate_limited_rest_call(cache_key, fetch)
        except ccxt.BaseError as e:
            logger.error(f"CCXT error fetching spot balances: {type(e).__name__}: {str(e)}")
            raise e

    async def get_spot_trade_history(self, symbol: str, limit: int = 20) -> List[Dict[str, Any]]:
        if not symbol:
            raise ValueError("Symbol is required.")
        if self.is_futures_mode():
            raise ValueError("Spot trade history is available only in spot mode.")

        exchange = await self._get_exchange()
        normalized_symbol = self._normalize_symbol(symbol)
        bounded_limit = max(1, min(100, int(limit)))

        try:
            async def fetch():
                return await exchange.fetch_my_trades(normalized_symbol, limit=bounded_limit)

            trades = await self._rate_limited_rest_call(
                f"spot_trade_history:{normalized_symbol}:{bounded_limit}",
                fetch,
                cache_ttl_ms=0,
                operation=f"fetch_my_trades symbol={normalized_symbol} limit={bounded_limit}",
            )

            rows: List[Dict[str, Any]] = []
            for trade in trades:
                fee = trade.get("fee") or {}
                rows.append(
                    {
                        "id": str(trade.get("id") or ""),
                        "symbol": str(trade.get("symbol") or normalized_symbol),
                        "side": str(trade.get("side") or "").lower(),
                        "amount": safe_float(trade.get("amount")) or 0.0,
                        "price": safe_float(trade.get("price")) or 0.0,
                        "cost": safe_float(trade.get("cost")) or 0.0,
                        "fee_cost": safe_float(fee.get("cost")),
                        "fee_currency": fee.get("currency"),
                        "timestamp": int(trade.get("timestamp")) if trade.get("timestamp") else None,
                        "datetime": trade.get("datetime"),
                    }
                )
            return rows
        except ccxt.BaseError as e:
            logger.error(
                f"CCXT error fetching spot trade history for {normalized_symbol}: "
                f"{type(e).__name__}: {str(e)}"
            )
            raise e

    async def get_funding_rate(self, symbol: str) -> Dict[str, Any]:
        self._require_futures_mode("Funding rate")
        if not symbol:
            raise ValueError("Symbol is required to fetch funding rate.")

        exchange = await self._get_exchange()
        try:

            async def fetch():
                data = await exchange.fetch_funding_rate(symbol)
                return {
                    "symbol": str(data.get("symbol") or symbol),
                    "fundingRate": safe_float(data.get("fundingRate")),
                    "timestamp": data.get("timestamp"),
                    "datetime": data.get("datetime"),
                    "nextFundingTimestamp": data.get("nextFundingTimestamp"),
                    "nextFundingDatetime": data.get("nextFundingDatetime"),
                    "markPrice": safe_float(data.get("markPrice")),
                    "indexPrice": safe_float(data.get("indexPrice")),
                }

            return await self._rate_limited_rest_call(f"funding_rate:{symbol}", fetch)
        except ccxt.BaseError as e:
            logger.error(f"CCXT error fetching funding rate for {symbol}: {type(e).__name__}: {str(e)}")
            raise e

    async def get_open_interest(self, symbol: str) -> Dict[str, Any]:
        self._require_futures_mode("Open interest")
        if not symbol:
            raise ValueError("Symbol is required to fetch open interest.")

        exchange = await self._get_exchange()
        try:

            async def fetch():
                data = await exchange.fetch_open_interest(symbol)
                return {
                    "symbol": str(data.get("symbol") or symbol),
                    "openInterestAmount": safe_float(data.get("openInterestAmount")),
                    "openInterestValue": safe_float(data.get("openInterestValue")),
                    "timestamp": data.get("timestamp"),
                    "datetime": data.get("datetime"),
                }

            return await self._rate_limited_rest_call(f"open_interest:{symbol}", fetch)
        except ccxt.BaseError as e:
            logger.error(f"CCXT error fetching open interest for {symbol}: {type(e).__name__}: {str(e)}")
            raise e

    async def get_order_book(self, symbol: str, limit: int = 20) -> Dict[str, Any]:
        if not symbol:
            raise ValueError("Symbol is required to fetch order book.")

        bounded_limit = max(5, min(100, int(limit)))
        exchange = await self._get_exchange()
        try:

            async def fetch():
                data = await exchange.fetch_order_book(symbol, limit=bounded_limit)
                bids = [[float(price), float(amount)] for price, amount in data.get("bids", [])]
                asks = [[float(price), float(amount)] for price, amount in data.get("asks", [])]
                return {
                    "symbol": symbol,
                    "limit": bounded_limit,
                    "timestamp": data.get("timestamp"),
                    "datetime": data.get("datetime"),
                    "bids": bids,
                    "asks": asks,
                }

            return await self._rate_limited_rest_call(f"order_book:{symbol}:{bounded_limit}", fetch)
        except ccxt.BaseError as e:
            logger.error(f"CCXT error fetching order book for {symbol}: {type(e).__name__}: {str(e)}")
            raise e

    async def close_all_positions(self) -> List[str]:
        self._require_futures_mode("Close all positions")
        exchange = await self._get_exchange()
        closed_symbols = []
        try:
            positions = await self.get_positions()
            for p in positions:
                # CCXT uses 'buy' to close a 'short' and 'sell' to close a 'long'
                side = "sell" if p.side.lower() == "long" else "buy"
                try:
                    await self._throttle_rest_request()
                    await self._log_binance_call(
                        "REST",
                        f"create_market_order symbol={p.symbol} side={side} amount={abs(p.contracts)} reduceOnly=True",
                        lambda: exchange.create_market_order(
                            symbol=p.symbol,
                            side=side,
                            amount=abs(p.contracts),
                            params={"reduceOnly": True},
                        ),
                    )
                    closed_symbols.append(p.symbol)
                except Exception as e:
                    logger.error(f"Failed to close position for {p.symbol}: {e}")
            return closed_symbols
        except Exception as e:
            logger.error(f"Error in close_all_positions: {e}")
            raise e

    async def get_position_history(self, limit: int = 10) -> List[dict]:
        exchange = await self._get_exchange()
        try:
            if self.is_spot_mode():
                async def fetch_spot():
                    return await exchange.fetch_ledger(limit=limit)

                ledger_rows = await self._rate_limited_rest_call(f"spot_ledger_history:{limit}", fetch_spot)
                return [
                    {
                        "symbol": row.get("symbol"),
                        "income": row.get("amount"),
                        "asset": row.get("currency"),
                        "time": row.get("timestamp"),
                        "info": row.get("type"),
                    }
                    for row in ledger_rows
                ]

            async def fetch():
                return await exchange.fapiPrivateGetIncome({"incomeType": "REALIZED_PNL", "limit": limit})

            return await self._rate_limited_rest_call(f"position_history:{limit}", fetch)
        except Exception as e:
            logger.error(f"Error fetching position history: {e}")
            raise e

    async def get_daily_pnl(self, days: int = 7) -> Dict[str, float]:
        """Fetch today's PNL live from Binance and persist earlier daily history in the database."""
        try:
            if self.is_spot_mode():
                return await self._fetch_daily_spot_cashflow(days)

            binance_daily_pnl = await self._fetch_daily_pnl_from_binance()
            today = datetime.now().date()
            start_day = today - timedelta(days=max(days - 1, 0))
            try:
                await self.sync_historical_daily_pnl(binance_daily_pnl)
            except Exception as e:
                if self._is_missing_daily_pnl_table_error(e):
                    logger.warning(
                        "Daily PNL history table is missing in the current schema. "
                        "Falling back to live Binance-only daily PNL."
                    )
                    return {
                        day.isoformat(): binance_daily_pnl.get(day, 0.0)
                        for day in (start_day + timedelta(days=offset) for offset in range(days))
                    }
                raise

            combined_daily_pnl: Dict[date, float] = {}

            combined_daily_pnl[today] = binance_daily_pnl.get(today, 0.0)

            try:
                async with SessionLocal() as db:
                    result = await db.execute(
                        select(DailyPnlHistory).where(
                            DailyPnlHistory.day >= start_day,
                            DailyPnlHistory.day < today,
                        )
                    )
                    for row in result.scalars():
                        combined_daily_pnl[row.day] = row.pnl
            except Exception as e:
                if self._is_missing_daily_pnl_table_error(e):
                    logger.warning(
                        "Daily PNL history table is missing while reading history. "
                        "Using live Binance-only daily PNL instead."
                    )
                    return {
                        day.isoformat(): binance_daily_pnl.get(day, 0.0)
                        for day in (start_day + timedelta(days=offset) for offset in range(days))
                    }
                raise

            for day in (start_day + timedelta(days=offset) for offset in range(days)):
                combined_daily_pnl.setdefault(day, 0.0)

            ordered_days = [start_day + timedelta(days=offset) for offset in range(days)]
            return {day.isoformat(): combined_daily_pnl[day] for day in ordered_days}
        except Exception as e:
            logger.error(f"Error fetching daily PNL: {e}")
            raise e

    async def _fetch_daily_pnl_from_binance(self) -> Dict[date, float]:
        """Fetch realized PNL from Binance and aggregate it by local calendar day."""
        self._require_futures_mode("Daily PNL")
        exchange = await self._get_exchange()
        income_history = await self._rate_limited_rest_call(
            "daily_pnl_income:1000",
            lambda: exchange.fapiPrivateGetIncome({"incomeType": "REALIZED_PNL", "limit": 1000}),
            cache_ttl_ms=5000,
        )

        daily_pnl: Dict[date, float] = {}
        for trade in income_history:
            time_ms = int(trade.get("time", 0))
            trade_day = datetime.fromtimestamp(time_ms / 1000).date()
            income = float(trade.get("income", 0))
            daily_pnl[trade_day] = daily_pnl.get(trade_day, 0.0) + income

        return daily_pnl

    async def _fetch_daily_spot_cashflow(self, days: int) -> Dict[str, float]:
        exchange = await self._get_exchange()
        today = datetime.now().date()
        start_day = today - timedelta(days=max(days - 1, 0))
        quote_assets = {"USDT", "USDC", "BUSD"}

        ledger_rows = await self._rate_limited_rest_call(
            "spot_daily_cashflow:1000",
            lambda: exchange.fetch_ledger(limit=1000),
            cache_ttl_ms=5000,
        )

        daily_cashflow: Dict[date, float] = {
            start_day + timedelta(days=offset): 0.0 for offset in range(days)
        }
        for row in ledger_rows:
            currency = str(row.get("currency") or "").upper()
            if currency not in quote_assets:
                continue
            timestamp = row.get("timestamp")
            if not timestamp:
                continue
            trade_day = datetime.fromtimestamp(int(timestamp) / 1000).date()
            if trade_day < start_day or trade_day > today:
                continue
            daily_cashflow[trade_day] = daily_cashflow.get(trade_day, 0.0) + (safe_float(row.get("amount")) or 0.0)

        ordered_days = [start_day + timedelta(days=offset) for offset in range(days)]
        return {day.isoformat(): daily_cashflow.get(day, 0.0) for day in ordered_days}

    async def sync_historical_daily_pnl(self, binance_daily_pnl: Optional[Dict[date, float]] = None) -> None:
        """Persist every daily PNL entry before today so historical data lives in the database."""
        self._require_futures_mode("Historical daily PNL sync")
        if binance_daily_pnl is None:
            binance_daily_pnl = await self._fetch_daily_pnl_from_binance()

        today = datetime.now().date()
        historical_pnl = {day: pnl for day, pnl in binance_daily_pnl.items() if day < today}
        if not historical_pnl:
            return

        async with SessionLocal() as db:
            try:
                result = await db.execute(
                    select(DailyPnlHistory).where(DailyPnlHistory.day.in_(historical_pnl.keys()))
                )
                existing_rows = {row.day: row for row in result.scalars()}

                for day, pnl in historical_pnl.items():
                    existing_row = existing_rows.get(day)
                    if existing_row:
                        existing_row.pnl = pnl
                    else:
                        db.add(DailyPnlHistory(day=day, pnl=pnl))

                await db.commit()
            except Exception:
                await db.rollback()
                raise

    async def get_positions(self, symbols: Optional[List[str]] = None, include_orders: bool = False) -> List[Position]:
        if self.is_spot_mode():
            return []
        exchange = await self._get_exchange()
        try:
            normalized_symbols = sorted(symbols or [])

            async def fetch_positions_raw():
                return await exchange.fetch_positions(symbols)

            positions_raw = await self._rate_limited_rest_call(
                f"positions:{normalized_symbols}:{include_orders}",
                fetch_positions_raw,
            )

            # Binance's fetch_positions doesn't always return leverage.
            # We fetch it from the position risk endpoint.
            risk_raw = []
            try:
                risk_raw = await self._rate_limited_rest_call(
                    "position_risk",
                    exchange.fapiPrivateV2GetPositionRisk,
                )
            except Exception as e:
                logger.warning(f"Could not fetch position risk for leverage: {e}")

            # Create a lookup table for leverage by symbol
            leverage_map = {r.get("symbol"): safe_float(r.get("leverage")) for r in risk_raw if r.get("symbol")}

            active_positions = []
            for p in positions_raw:
                if float(p.get("contracts", 0)) != 0:
                    # Get raw symbol ID used by Binance (e.g. BTCUSDT) to match with risk endpoint
                    market_id = p.get("info", {}).get("symbol")

                    position = Position(
                        symbol=str(p["symbol"]),
                        contracts=float(p["contracts"]),
                        entryPrice=safe_float(p.get("entryPrice")),
                        markPrice=safe_float(p.get("markPrice")),
                        unrealizedPnl=safe_float(p.get("unrealizedPnl")),
                        leverage=leverage_map.get(market_id) or safe_float(p.get("leverage")),
                        liquidationPrice=safe_float(p.get("info", {}).get("liquidationPrice")),
                        side=str(p["side"]),
                        notional=safe_float(p.get("notional")),
                        timestamp=int(p["timestamp"]) if p.get("timestamp") else None,
                    )

                    if include_orders:
                        try:
                            open_orders = await self.get_open_orders(position.symbol)
                            # We return all open orders for this symbol to be safe
                            position.orders = open_orders
                        except Exception as e:
                            logger.warning(f"Could not fetch open orders for {position.symbol}: {e}")

                    active_positions.append(position)
            return active_positions
        except ccxt.BaseError as e:
            logger.error(f"CCXT error fetching positions: {type(e).__name__}: {str(e)}")
            raise e

    async def get_active_position(self, symbol: str) -> Optional[Position]:
        """Fetch a single active position by symbol, if it still exists on Binance."""
        if self.is_spot_mode():
            return None
        positions = await self.get_positions(symbols=[symbol])
        for position in positions:
            if position.symbol == symbol:
                return position
        return None

    async def watch_positions_loop(self, callback_func):
        """
        Long-running background task that uses WebSockets to listen for position updates.
        When an update is pushed from Binance, it yields the list of positions to the callback.
        """
        self._require_futures_mode("Position WebSocket monitor")
        exchange = await self._get_pro_exchange()
        consecutive_errors = 0
        is_disconnected = False

        while True:
            try:
                # This blocks until a new position update is received via WebSocket
                positions_raw = await self._log_binance_call(
                    "WS",
                    "watch_positions",
                    exchange.watch_positions,
                )
                consecutive_errors = 0  # Reset on success

                if is_disconnected:
                    is_disconnected = False
                    message = "✅ WebSocket reconnected. Real-time monitoring resumed."
                    if asyncio.iscoroutinefunction(callback_func):
                        asyncio.create_task(callback_func(None, error=message))
                    else:
                        callback_func(None, error=message)

                # Fetch risk endpoint to map leverages just like the REST version
                risk_raw = []
                try:
                    risk_raw = await self._log_binance_call(
                        "REST",
                        "fapiPrivateV2GetPositionRisk (watch loop)",
                        exchange.fapiPrivateV2GetPositionRisk,
                    )
                except Exception as e:
                    logger.warning(f"Could not fetch position risk for leverage in watcher: {e}")

                leverage_map = {r.get("symbol"): safe_float(r.get("leverage")) for r in risk_raw if r.get("symbol")}

                active_positions = []
                for p in positions_raw:
                    if float(p.get("contracts", 0)) != 0:
                        market_id = p.get("info", {}).get("symbol")
                        position = Position(
                            symbol=str(p["symbol"]),
                            contracts=float(p["contracts"]),
                            entryPrice=safe_float(p.get("entryPrice")),
                            markPrice=safe_float(p.get("markPrice")),
                            unrealizedPnl=safe_float(p.get("unrealizedPnl")),
                            leverage=leverage_map.get(market_id) or safe_float(p.get("leverage")),
                            liquidationPrice=safe_float(p.get("info", {}).get("liquidationPrice")),
                            side=str(p["side"]),
                            notional=safe_float(p.get("notional")),
                            timestamp=int(p["timestamp"]) if p.get("timestamp") else None,
                        )
                        active_positions.append(position)

                # Schedule the callback without blocking the websocket loop
                if asyncio.iscoroutinefunction(callback_func):
                    asyncio.create_task(callback_func(active_positions))
                else:
                    callback_func(active_positions)

            except ccxt.NetworkError as e:
                consecutive_errors += 1
                reconnect_delay = max(
                    settings.BINANCE_WS_RECONNECT_MIN_INTERVAL_MS / 1000,
                    min(60, 2 ** min(consecutive_errors - 1, 5)),
                )
                logger.warning(
                    f"WebSocket NetworkError: {e}. Reconnecting in {reconnect_delay:.1f}s... "
                    f"(Attempt {consecutive_errors})"
                )
                if not is_disconnected:
                    is_disconnected = True
                    message = "⚠️ WebSocket connection lost. Automatic real-time monitoring is currently down."
                    if asyncio.iscoroutinefunction(callback_func):
                        asyncio.create_task(callback_func(None, error=message))
                await asyncio.sleep(reconnect_delay)
            except Exception as e:
                consecutive_errors += 1
                reconnect_delay = max(
                    settings.BINANCE_WS_RECONNECT_MIN_INTERVAL_MS / 1000,
                    min(60, 2 ** min(consecutive_errors - 1, 5)),
                )
                logger.error(
                    f"WebSocket Error: {type(e).__name__}: {str(e)}. "
                    f"Reconnecting in {reconnect_delay:.1f}s... (Attempt {consecutive_errors})"
                )
                if not is_disconnected:
                    is_disconnected = True
                    message = f"⚠️ Critical WebSocket error: {type(e).__name__}. Monitoring is down."
                    if asyncio.iscoroutinefunction(callback_func):
                        asyncio.create_task(callback_func(None, error=message))
                await asyncio.sleep(reconnect_delay)


crypto_service = CryptoService()
