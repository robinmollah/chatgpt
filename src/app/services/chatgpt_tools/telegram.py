from typing import Any, Dict, List

import httpx

from app.core.config import settings

SEND_TELEGRAM_MESSAGE_SCHEMA: Dict[str, Any] = {
    "type": "function",
    "name": "send_telegram_message",
    "description": "Sends a Telegram message to all configured chat IDs.",
    "parameters": {
        "type": "object",
        "properties": {
            "message": {
                "type": "string",
                "description": "The message text to send to Telegram.",
            }
        },
        "required": ["message"],
        "additionalProperties": False,
    },
    "strict": True,
}


async def send_telegram_message(message: str) -> Dict[str, Any]:
    if not settings.TELEGRAM_BOT_TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN is not configured.")
    if not settings.TELEGRAM_CHAT_IDS:
        raise ValueError("TELEGRAM_CHAT_IDS is not configured.")

    api_url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendMessage"
    sent_chat_ids: List[str] = []

    async with httpx.AsyncClient() as client:
        for chat_id in settings.TELEGRAM_CHAT_IDS:
            response = await client.post(
                api_url,
                json={"chat_id": chat_id, "text": message},
                timeout=30.0,
            )
            response.raise_for_status()
            sent_chat_ids.append(chat_id)

    return {"status": "sent", "chat_ids": sent_chat_ids, "message": message}
