from typing import List, Optional
import ccxt.async_support as ccxt
from app.schemas.candle import Candle

class CryptoService:
    def __init__(self, exchange_id: str = "binance"):
        self.exchange_id = exchange_id

    async def get_ohlcv(
        self, symbol: str, timeframe: str = "1h", limit: int = 100
    ) -> List[Candle]:
        exchange_class = getattr(ccxt, self.exchange_id)
        exchange = exchange_class()
        try:
            # Fetch OHLCV: [[timestamp, open, high, low, close, volume], ...]
            ohlcv = await exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
            return [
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
        except Exception as e:
            # Handle potential CCXT exceptions (e.g. invalid symbol, network error)
            raise e
        finally:
            await exchange.close()

crypto_service = CryptoService()
