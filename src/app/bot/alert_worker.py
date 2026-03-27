import asyncio
import logging
from datetime import datetime
from typing import Dict, List

from aiogram import Bot
from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.alert import Alert
from app.services.crypto import crypto_service

logger = logging.getLogger("autotrader.bot.alert_worker")


def _is_alert_triggered(alert: Alert, current_price: float) -> bool:
    if alert.condition == ">":
        return current_price > alert.price
    if alert.condition == "<":
        return current_price < alert.price
    if alert.condition == ">=":
        return current_price >= alert.price
    if alert.condition == "<=":
        return current_price <= alert.price
    return False


def _build_alert_message(alert: Alert, current_price: float) -> str:
    emoji = "🔔"
    message = (
        f"{emoji} *PRICE ALERT TRIGGERED*\n\n"
        f"*{alert.symbol}* {alert.condition} `{alert.price}`\n"
        f"Current Price: `{current_price}`\n"
    )
    if alert.description:
        message += f"\nNote: {alert.description}"
    return message


async def _load_active_alerts(db) -> List[Alert]:
    result = await db.execute(select(Alert).where(Alert.is_active.is_(True), Alert.is_triggered.is_(False)))
    return result.scalars().all()


async def _fetch_prices_for_symbols(symbols: List[str]) -> Dict[str, float]:
    if not symbols:
        return {}

    try:
        return await crypto_service.watch_live_prices(symbols)
    except Exception as websocket_error:
        logger.warning(f"WebSocket price watch failed, falling back to REST ticker fetch: {websocket_error}")
        return await crypto_service.get_tickers(symbols)


async def _process_active_alerts(bot: Bot, active_alerts: List[Alert], current_prices: Dict[str, float]) -> int:
    triggered_count = 0
    alert_ids = [alert.id for alert in active_alerts]
    if not alert_ids:
        return 0

    async with SessionLocal() as db:
        result = await db.execute(select(Alert).where(Alert.id.in_(alert_ids)))
        persisted_alerts = result.scalars().all()

        for alert in persisted_alerts:
            current_price = current_prices.get(alert.symbol)
            if current_price is None:
                continue

            if not _is_alert_triggered(alert, current_price):
                continue

            logger.info(
                f"Alert Triggered: {alert.symbol} {alert.condition} {alert.price} "
                f"(Current: {current_price})"
            )

            message = _build_alert_message(alert, current_price)
            if settings.TELEGRAM_CHAT_IDS:
                for chat_id in settings.TELEGRAM_CHAT_IDS:
                    try:
                        await bot.send_message(chat_id, message)
                    except Exception as e:
                        logger.error(f"Failed to send alert to {chat_id}: {e}")

            alert.is_triggered = True
            alert.triggered_at = datetime.now()
            alert.is_active = False
            triggered_count += 1

        await db.commit()

    return triggered_count


async def monitor_database_alerts(bot: Bot, idle_poll_seconds: int = 5, websocket_error_sleep_seconds: int = 5):
    """Background task to watch active alerts via WebSocket with REST fallback."""
    logger.info("Starting database alert monitor with live WebSocket prices")

    while True:
        try:
            async with SessionLocal() as db:
                active_alerts = await _load_active_alerts(db)

                if not active_alerts:
                    await asyncio.sleep(idle_poll_seconds)
                    continue

                symbols = sorted({alert.symbol for alert in active_alerts})

            current_prices = await _fetch_prices_for_symbols(symbols)

            if not current_prices:
                await asyncio.sleep(websocket_error_sleep_seconds)
                continue

            await _process_active_alerts(bot, active_alerts, current_prices)
        except asyncio.CancelledError:
            logger.info("Database alert monitor cancelled")
            raise
        except Exception as e:
            logger.error(f"Unexpected error in alert worker: {e}")
            await asyncio.sleep(websocket_error_sleep_seconds)
