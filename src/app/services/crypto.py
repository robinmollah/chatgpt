import json
from typing import List, Optional
import ccxt.async_support as ccxt
from app.schemas.candle import Candle
from app.schemas.order import Order
from app.schemas.position import Position
from app.core.redis import redis_client
from app.core.config import settings

class CryptoService:
    def __init__(self, exchange_id: str = "binance"):
        self.exchange_id = exchange_id

    async def _get_authenticated_exchange(self):
        if not settings.BINANCE_API_KEY or not settings.BINANCE_API_SECRET:
            raise ValueError("Binance API Key and Secret are required for this action.")

        exchange_class = getattr(ccxt, self.exchange_id)
        return exchange_class({
            'apiKey': settings.BINANCE_API_KEY,
            'secret': settings.BINANCE_API_SECRET,
            'options': {
                'defaultType': 'future',  # Ensure we are in futures mode
            },
        })

    async def get_ohlcv(
        self, symbol: str, timeframe: str = "1h", limit: int = 100
    ) -> List[Candle]:
        cache_key = f"candles:{self.exchange_id}:{symbol}:{timeframe}:{limit}"
        
        # Try to get from cache
        cached_data = await redis_client.get(cache_key)
        if cached_data:
            candles_raw = json.loads(cached_data)
            return [Candle(**c) for c in candles_raw]

        # If not in cache, fetch from exchange
        exchange_class = getattr(ccxt, self.exchange_id)
        exchange = exchange_class()
        try:
            # Fetch OHLCV: [[timestamp, open, high, low, close, volume], ...]
            ohlcv = await exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
            candles = [
                Candle(
                    timestamp=int(c[0]),
                    open=float(c[1]),
                    high=float(c[2]),
                    low=float(c[3]),
                    close=float(c[4]),
                    volume=float(c[5])
                )
                for c in ohlcv
            ]
            
            # Store in cache
            await redis_client.setex(
                cache_key,
                settings.REDIS_TTL,
                json.dumps([c.model_dump() for c in candles])
            )
            
            return candles
        except Exception as e:
            # Handle potential CCXT exceptions (e.g. invalid symbol, network error)
            raise e
        finally:
            await exchange.close()

    async def get_open_orders(self, symbol: str) -> List[Order]:
        """
        Fetch open orders from Binance Futures.
        """
        if not symbol:
            raise ValueError("Symbol is required to fetch open orders.")

        exchange = await self._get_authenticated_exchange()
        
        try:
            open_orders_raw = await exchange.fetch_open_orders(symbol)
            orders = [
                Order(
                    id=str(o['id']),
                    symbol=str(o['symbol']),
                    type=str(o['type']),
                    side=str(o['side']),
                    price=float(o['price']),
                    amount=float(o['amount']),
                    filled=float(o['filled']),
                    remaining=float(o['remaining']),
                    status=str(o['status']),
                    timestamp=int(o['timestamp'])
                )
                for o in open_orders_raw
            ]
            return orders
        except Exception as e:
            raise e
        finally:
            await exchange.close()

    async def get_positions(self, symbols: Optional[List[str]] = None) -> List[Position]:
        """
        Fetch current active futures positions from Binance.
        """
        exchange = await self._get_authenticated_exchange()
        
        try:
            positions_raw = await exchange.fetch_positions(symbols)
            # Filter to show only active holding positions (contracts > 0 or < 0)
            active_positions = [
                Position(
                    symbol=str(p['symbol']),
                    contracts=float(p['contracts']),
                    entryPrice=float(p['entryPrice']) if p.get('entryPrice') else None,
                    markPrice=float(p['markPrice']) if p.get('markPrice') else None,
                    unrealizedPnl=float(p['unrealizedPnl']) if p.get('unrealizedPnl') else None,
                    leverage=float(p['leverage']) if p.get('leverage') else None,
                    side=str(p['side']),
                    notional=float(p['notional']) if p.get('notional') else None,
                    timestamp=int(p['timestamp']) if p.get('timestamp') else None
                )
                for p in positions_raw if float(p.get('contracts', 0)) != 0
            ]
            return active_positions
        except Exception as e:
            raise e
        finally:
            await exchange.close()

crypto_service = CryptoService()
