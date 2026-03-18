import asyncio
import logging
from datetime import datetime
from aiogram import Bot
from sqlalchemy import select, update
from app.db.session import SessionLocal
from app.models.alert import Alert
from app.services.crypto import crypto_service
from app.core.config import settings

logger = logging.getLogger("autotrader.bot.alert_worker")

async def monitor_database_alerts(bot: Bot, interval_seconds: int = 30):
    """
    Background task to check active database alerts against live prices.
    """
    logger.info(f"Starting database alert monitor (interval: {interval_seconds}s)")
    
    while True:
        try:
            async with SessionLocal() as db:
                # Fetch active, non-triggered alerts
                result = await db.execute(
                    select(Alert).where(Alert.is_active == True, Alert.is_triggered == False)
                )
                active_alerts = result.scalars().all()
                
                if not active_alerts:
                    await asyncio.sleep(interval_seconds)
                    continue
                
                # Get unique symbols
                symbols = list(set(alert.symbol for alert in active_alerts))
                
                # Fetch current prices
                try:
                    current_prices = await crypto_service.get_tickers(symbols)
                except Exception as e:
                    logger.error(f"Error fetching prices for alerts: {e}")
                    await asyncio.sleep(interval_seconds)
                    continue
                
                for alert in active_alerts:
                    current_price = current_prices.get(alert.symbol)
                    if current_price is None:
                        continue
                    
                    triggered = False
                    if alert.condition == ">" and current_price > alert.price:
                        triggered = True
                    elif alert.condition == "<" and current_price < alert.price:
                        triggered = True
                    elif alert.condition == ">=" and current_price >= alert.price:
                        triggered = True
                    elif alert.condition == "<=" and current_price <= alert.price:
                        triggered = True
                    
                    if triggered:
                        logger.info(f"Alert Triggered: {alert.symbol} {alert.condition} {alert.price} (Current: {current_price})")
                        
                        # Send Notification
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
                        
                        # Mark as triggered in DB
                        alert.is_triggered = True
                        alert.triggered_at = datetime.now()
                        alert.is_active = False # One-time alerts by default
                
                await db.commit()
                
        except Exception as e:
            logger.error(f"Unexpected error in alert worker: {e}")
        
        await asyncio.sleep(interval_seconds)
