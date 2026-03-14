import json
from typing import List, Optional
import ccxt.async_support as ccxt
from app.schemas.candle import Candle
from app.core.redis import redis_client
from app.core.config import settings

class CryptoService:
    def __init__(self, exchange_id: str = "binance"):
        self.exchange_id = exchange_id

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

crypto_service = CryptoService()
