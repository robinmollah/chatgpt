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
PNL_ALERT_SYMBOLS = {"PNL", "TOTAL_PNL", "PNL_TOTAL"}


def _is_pnl_alert_symbol(symbol: str | None) -> bool:
    if not symbol:
        return False
    return symbol.strip().upper() in PNL_ALERT_SYMBOLS


async def _fetch_total_unrealized_pnl() -> float:
    positions = await crypto_service.get_positions()
    return sum((position.unrealizedPnl or 0.0) for position in positions)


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
    if _is_pnl_alert_symbol(alert.symbol):
        message = (
            f"{emoji} *PNL ALERT TRIGGERED*\n\n"
            f"*TOTAL PNL* {alert.condition} `{alert.price}`\n"
            f"Current PNL: `{current_price}`\n"
        )
        if alert.description:
            message += f"\nNote: {alert.description}"
        return message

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

    price_symbols = sorted({symbol for symbol in symbols if not _is_pnl_alert_symbol(symbol)})
    needs_pnl = any(_is_pnl_alert_symbol(symbol) for symbol in symbols)
    values: Dict[str, float] = {}

    if price_symbols:
        try:
            values.update(await crypto_service.watch_live_prices(price_symbols))
        except Exception as websocket_error:
            logger.warning(f"WebSocket price watch failed, falling back to REST ticker fetch: {websocket_error}")
            values.update(await crypto_service.get_tickers(price_symbols))

    if needs_pnl:
        try:
            pnl_value = await _fetch_total_unrealized_pnl()
            for symbol in symbols:
                if _is_pnl_alert_symbol(symbol):
                    values[symbol] = pnl_value
        except Exception as pnl_error:
            logger.warning(f"Could not fetch total unrealized PNL for alerts: {pnl_error}")

    return values


def _resolve_observed_value(alert: Alert, current_prices: Dict[str, float]) -> float | None:
    if _is_pnl_alert_symbol(alert.symbol):
        value = current_prices.get(alert.symbol)
        if value is not None:
            return value
        return current_prices.get("PNL")

    try:
        value = current_prices.get(alert.symbol)
        if value is not None:
            return value
        return current_prices.get((alert.symbol or "").upper())
    except Exception:
        return None


async def _process_active_alerts(bot: Bot, active_alerts: List[Alert], current_prices: Dict[str, float]) -> int:
    triggered_count = 0
    alert_ids = [alert.id for alert in active_alerts]
    if not alert_ids:
        return 0

    async with SessionLocal() as db:
        result = await db.execute(select(Alert).where(Alert.id.in_(alert_ids)))
        persisted_alerts = result.scalars().all()

        for alert in persisted_alerts:
            current_price = _resolve_observed_value(alert, current_prices)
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
