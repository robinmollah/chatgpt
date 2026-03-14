from redis.asyncio import Redis
from app.core.config import settings

redis_client = Redis(
    host=settings.REDIS_SERVER,
    port=settings.REDIS_PORT,
    decode_responses=True
)
