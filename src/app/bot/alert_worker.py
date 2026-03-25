import asyncio
import logging
from datetime import datetime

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


async def monitor_database_alerts(bot: Bot, idle_poll_seconds: int = 5):
    """
    Background task to watch live prices for active alerts via WebSocket.
    """
    logger.info("Starting database alert monitor with live WebSocket prices")

    while True:
        try:
            async with SessionLocal() as db:
                result = await db.execute(
                    select(Alert).where(Alert.is_active.is_(True), Alert.is_triggered.is_(False))
                )
                active_alerts = result.scalars().all()

                if not active_alerts:
                    await asyncio.sleep(idle_poll_seconds)
                    continue

                symbols = sorted({alert.symbol for alert in active_alerts})

            try:
                current_prices = await crypto_service.watch_live_prices(symbols)
            except Exception as e:
                logger.error(f"Error watching live prices for alerts: {e}")
                await asyncio.sleep(idle_poll_seconds)
                continue

            if not current_prices:
                continue

            async with SessionLocal() as db:
                result = await db.execute(
                    select(Alert).where(Alert.is_active.is_(True), Alert.is_triggered.is_(False))
                )
                active_alerts = result.scalars().all()

                for alert in active_alerts:
                    current_price = current_prices.get(alert.symbol)
                    if current_price is None:
                        continue

                    if _is_alert_triggered(alert, current_price):
                        logger.info(
                            f"Alert Triggered: {alert.symbol} {alert.condition} {alert.price} "
                            f"(Current: {current_price})"
                        )

                        emoji = "🔔"
                        message = (
                            f"{emoji} *PRICE ALERT TRIGGERED*\n\n"
                            f"*{alert.symbol}* {alert.condition} `{alert.price}`\n"
                            f"Current Price: `{current_price}`\n"
                        )
                        if alert.description:
                            message += f"\nNote: {alert.description}"
                        
                        if settings.TELEGRAM_CHAT_IDS:
                            for chat_id in settings.TELEGRAM_CHAT_IDS:
                                try:
                                    await bot.send_message(chat_id, message)
                                except Exception as e:
                                    logger.error(f"Failed to send alert to {chat_id}: {e}")

                        alert.is_triggered = True
                        alert.triggered_at = datetime.now()
                        alert.is_active = False

                await db.commit()

        except asyncio.CancelledError:
            logger.info("Database alert monitor cancelled")
            raise
        except Exception as e:
            logger.error(f"Unexpected error in alert worker: {e}")
