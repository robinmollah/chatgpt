import json
import logging
import socket
from datetime import date, datetime
from typing import Any, Dict, List, Optional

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

from app.core.config import settings
from app.core.redis import redis_client
from app.db.session import SessionLocal
from app.models.daily_pnl_history import DailyPnlHistory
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
    def __init__(self, exchange_id: str = "binanceusdm"):
        # We explicitly use binanceusdm to avoid mixed spot/margin/futures routing
        self.exchange_id = exchange_id
        # Singleton instance for CCXT REST
        self._exchange: Optional[ccxt.Exchange] = None
        # Singleton instance for CCXT WebSockets
        self._pro_exchange: Optional[ccxt_pro.Exchange] = None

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
                "options": {
                    "defaultType": "future",
                    "adjustForTimeDifference": True,
                    "recvWindow": 10000,
                },
            }
        )
        self._exchange.set_sandbox_mode(settings.BINANCE_USE_TESTNET)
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
                "options": {
                    "defaultType": "future",
                    "adjustForTimeDifference": True,
                },
            }
        )
        self._pro_exchange.set_sandbox_mode(settings.BINANCE_USE_TESTNET)
        return self._pro_exchange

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
            tickers = await exchange.fetch_tickers(symbols)
            return {symbol: float(ticker["last"]) for symbol, ticker in tickers.items() if ticker.get("last")}
        except ccxt.BaseError as e:
            logger.error(f"CCXT error fetching tickers: {type(e).__name__}: {str(e)}")
            raise e

    async def get_ohlcv(self, symbol: str, timeframe: str = "1h", limit: int = 100) -> List[Candle]:

        cache_key = f"candles:{self.exchange_id}:{symbol}:{timeframe}:{limit}"

        cached_data = await redis_client.get(cache_key)
        if cached_data:
            return [Candle(**c) for c in json.loads(cached_data)]

        exchange = await self._get_exchange()
        try:
            ohlcv = await exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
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
        except ccxt.BaseError as e:
            logger.error(f"CCXT error fetching open orders: {type(e).__name__}: {str(e)}")
            raise e

    async def close_all_positions(self) -> List[str]:
        exchange = await self._get_exchange()
        closed_symbols = []
        try:
            positions = await self.get_positions()
            for p in positions:
                # CCXT uses 'buy' to close a 'short' and 'sell' to close a 'long'
                side = "sell" if p.side.lower() == "long" else "buy"
                try:
                    await exchange.create_market_order(
                        symbol=p.symbol, side=side, amount=abs(p.contracts), params={"reduceOnly": True}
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
            # Fetch income history filtered by REALIZED_PNL
            income_history = await exchange.fapiPrivateGetIncome({"incomeType": "REALIZED_PNL", "limit": limit})
            return income_history
        except Exception as e:
            logger.error(f"Error fetching position history: {e}")
            raise e

    async def get_daily_pnl(self, days: int = 7) -> Dict[str, float]:
        """Fetch today's PNL live from Binance and persist earlier daily history in the database."""
        try:
            binance_daily_pnl = await self._fetch_daily_pnl_from_binance()
            await self.sync_historical_daily_pnl(binance_daily_pnl)

            today = datetime.now().date()
            combined_daily_pnl: Dict[date, float] = {}

            if today in binance_daily_pnl:
                combined_daily_pnl[today] = binance_daily_pnl[today]

            historical_limit = max(days - len(combined_daily_pnl), 0)
            if historical_limit > 0:
                async with SessionLocal() as db:
                    result = await db.execute(
                        select(DailyPnlHistory)
                        .order_by(DailyPnlHistory.day.desc())
                        .limit(historical_limit)
                    )
                    for row in result.scalars():
                        combined_daily_pnl[row.day] = row.pnl

            sorted_dates = sorted(combined_daily_pnl.keys(), reverse=True)[:days]
            return {day.isoformat(): combined_daily_pnl[day] for day in sorted_dates}
        except Exception as e:
            logger.error(f"Error fetching daily PNL: {e}")
            raise e

    async def _fetch_daily_pnl_from_binance(self) -> Dict[date, float]:
        """Fetch realized PNL from Binance and aggregate it by local calendar day."""
        exchange = await self._get_exchange()
        income_history = await exchange.fapiPrivateGetIncome({"incomeType": "REALIZED_PNL", "limit": 1000})

        daily_pnl: Dict[date, float] = {}
        for trade in income_history:
            time_ms = int(trade.get("time", 0))
            trade_day = datetime.fromtimestamp(time_ms / 1000).date()
            income = float(trade.get("income", 0))
            daily_pnl[trade_day] = daily_pnl.get(trade_day, 0.0) + income

        return daily_pnl

    async def sync_historical_daily_pnl(self, binance_daily_pnl: Optional[Dict[date, float]] = None) -> None:
        """Persist every daily PNL entry before today so historical data lives in the database."""
        if binance_daily_pnl is None:
            binance_daily_pnl = await self._fetch_daily_pnl_from_binance()

        today = datetime.now().date()
        historical_pnl = {day: pnl for day, pnl in binance_daily_pnl.items() if day < today}
        if not historical_pnl:
            return

        async with SessionLocal() as db:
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

    async def get_positions(self, symbols: Optional[List[str]] = None, include_orders: bool = False) -> List[Position]:
        exchange = await self._get_exchange()
        try:
            positions_raw = await exchange.fetch_positions(symbols)

            # Binance's fetch_positions doesn't always return leverage.
            # We fetch it from the position risk endpoint.
            risk_raw = []
            try:
                risk_raw = await exchange.fapiPrivateV2GetPositionRisk()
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
        exchange = await self._get_pro_exchange()
        import asyncio

        consecutive_errors = 0
        is_disconnected = False

        while True:
            try:
                # This blocks until a new position update is received via WebSocket
                positions_raw = await exchange.watch_positions()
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
                    risk_raw = await exchange.fapiPrivateV2GetPositionRisk()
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
                logger.warning(f"WebSocket NetworkError: {e}. Reconnecting in 5s... (Attempt {consecutive_errors})")
                if not is_disconnected:
                    is_disconnected = True
                    message = "⚠️ WebSocket connection lost. Automatic real-time monitoring is currently down."
                    if asyncio.iscoroutinefunction(callback_func):
                        asyncio.create_task(callback_func(None, error=message))
                await asyncio.sleep(5)
            except Exception as e:
                consecutive_errors += 1
                logger.error(
                    f"WebSocket Error: {type(e).__name__}: {str(e)}. "
                    f"Reconnecting in 5s... (Attempt {consecutive_errors})"
                )
                if not is_disconnected:
                    is_disconnected = True
                    message = f"⚠️ Critical WebSocket error: {type(e).__name__}. Monitoring is down."
                    if asyncio.iscoroutinefunction(callback_func):
                        asyncio.create_task(callback_func(None, error=message))
                await asyncio.sleep(5)


crypto_service = CryptoService()
