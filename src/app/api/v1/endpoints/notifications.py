import logging
from typing import Any

from fastapi import APIRouter, HTTPException

from app.bot.main import send_telegram_notification
from app.schemas.notification import NotificationCreate

logger = logging.getLogger("autotrader.api")
router = APIRouter()


@router.post("/")
async def send_notification(
    notification_in: NotificationCreate,
) -> Any:
    """
    Send a raw notification message to all configured Telegram chats.
    """
    try:
        await send_telegram_notification(notification_in.message)
        return {"status": "ok", "message": "Notification sent"}
    except Exception as e:
        logger.error(f"Error sending notification: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error sending notification: {str(e)}")
