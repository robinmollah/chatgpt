import logging

from aiogram import Bot, Dispatcher, types
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command

from app.core.config import settings
from app.services.chatgpt import chatgpt_service
from app.services.crypto import crypto_service

logger = logging.getLogger(__name__)

bot: Bot | None = None
dp = Dispatcher()

def auth_required(func):
    """Decorator to restrict bot commands to the configured TELEGRAM_CHAT_IDS."""
    async def wrapper(message: types.Message, *args, **kwargs):
        user_id = str(message.from_user.id)
        logger.info(f"Received message from {user_id}: {message.text or '[no text]'}")
        
        if settings.TELEGRAM_CHAT_IDS and user_id not in settings.TELEGRAM_CHAT_IDS:
            logger.warning(f"Unauthorized access attempt from {user_id}. Allowed IDs: {settings.TELEGRAM_CHAT_IDS}")
            # Optional: send a message back so the user knows they are blocked
            # await message.answer("🚫 You are not authorized to use this bot.")
            return
        return await func(message, *args, **kwargs)
    return wrapper

@dp.message(Command("start"))
@auth_required
async def cmd_start(message: types.Message, **kwargs):
    logger.info("Handling /start command")
    await message.answer(
        "Welcome to the Autotrader Bot! 🚀\n\n"
        "Available commands:\n"
        "/positions - View active positions\n"
        "/balance - Check account balance\n"
        "/analyze <symbol> <timeframe> - Request AI analysis\n"
        "/closeall - Emergency market close all positions\n"
    )

@dp.message(Command("positions"))
@auth_required
async def cmd_positions(message: types.Message, **kwargs):
    logger.info("Handling /positions command")
    try:
        positions = await crypto_service.get_positions(include_orders=True)
        if not positions:
            await message.answer("No active positions.")
            return

        response_lines = ["📊 *Active Positions:*"]
        for p in positions:
            emoji = "🟢" if p.side and p.side.lower() == "long" else "🔴"
            pnl_emoji = "🟩" if (p.unrealizedPnl or 0) > 0 else "🟥"
            response_lines.append(
                f"{emoji} *{p.symbol}* ({p.leverage}x)\n"
                f"Entry: {p.entryPrice}\n"
                f"Mark: {p.markPrice}\n"
                f"PNL: {p.unrealizedPnl} {pnl_emoji}\n"
                f"Size: {p.contracts}\n"
            )
        await message.answer("\n".join(response_lines))
    except Exception as e:
        logger.error(f"Error fetching positions: {e}")
        await message.answer("⚠️ Error fetching positions.")

@dp.message(Command("balance"))
@auth_required
async def cmd_balance(message: types.Message, **kwargs):
    logger.info("Handling /balance command")
    try:
        exchange = await crypto_service._get_exchange()
        balance = await exchange.fetch_balance()
        usdt_balance = balance.get("USDT", {})
        free = usdt_balance.get("free", 0)
        used = usdt_balance.get("used", 0)
        total = usdt_balance.get("total", 0)
        
        await message.answer(
            f"💰 *Wallet Balance (USDT)*\n\n"
            f"Total: `{total:.2f}`\n"
            f"Free: `{free:.2f}`\n"
            f"Used: `{used:.2f}`"
        )
    except Exception as e:
        logger.error(f"Error fetching balance: {e}")
        await message.answer("⚠️ Error fetching balance.")

@dp.message(Command("analyze"))
@auth_required
async def cmd_analyze(message: types.Message, **kwargs):
    logger.info("Handling /analyze command")
    args = message.text.split()[1:]
    if len(args) < 2:
        await message.answer("Usage: `/analyze <symbol> <timeframe>`\nExample: `/analyze BTC/USDT 1h`")
        return
    
    symbol = args[0]
    timeframe = args[1]
    
    status_msg = await message.answer(f"🔍 Analyzing {symbol} on {timeframe} timeframe... please wait.")
    
    try:
        candles = await crypto_service.get_ohlcv(symbol, timeframe, limit=200)
        
        # Simple formatting for AI
        data_summary = f"Recent 50 candles for {symbol} ({timeframe}):\n"
        for c in candles[-5:]: # only send last 5 to not blow up prompt easily, or send all in compressed
            data_summary += f"T: {c.timestamp}, O: {c.open}, H: {c.high}, L: {c.low}, C: {c.close}, V: {c.volume}\n"
        
        prompt = (
            f"Act as an expert crypto analyst. Analyze the following data for {symbol} "
            f"on the {timeframe} timeframe and provide a concise, actionable summary of the trend, "
            f"support/resistance levels, and a recommendation.\n\n{data_summary}"
        )
        
        response = await chatgpt_service.get_completion(prompt=prompt, disable_history=True)
        
        if response.error:
            await status_msg.edit_text(f"⚠️ Analysis failed: {response.error}")
        else:
            analysis_text = ""
            for item in response.content:
                if item.type == "text":
                    analysis_text += item.text
            
            await status_msg.edit_text(f"📈 *Analysis for {symbol} ({timeframe})*\n\n{analysis_text}")
            
    except Exception as e:
        logger.error(f"Error during analysis: {e}")
        await status_msg.edit_text("⚠️ An error occurred during analysis.")

@dp.message(Command("closeall"))
@auth_required
async def cmd_closeall(message: types.Message, **kwargs):
    logger.info("Handling /closeall command")
    status_msg = await message.answer("🚨 Initiating emergency market close for all active futures positions...")
    
    try:
        closed = await crypto_service.close_all_positions()
        if not closed:
            await status_msg.edit_text("✅ No active positions found to close.")
        else:
            symbols = ", ".join(closed)
            await status_msg.edit_text(f"🛑 *Emergency Close Successful!*\n\nPositions closed for: {symbols}")
    except Exception as e:
        logger.error(f"Error during closeall: {e}")
        await status_msg.edit_text("⚠️ An error occurred while trying to close positions.")

async def start_bot():
    global bot
    if not settings.TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN is not set. Telegram bot will not start.")
        return

    try:
        bot = Bot(token=settings.TELEGRAM_BOT_TOKEN, default=DefaultBotProperties(parse_mode="Markdown"))
        me = await bot.get_me()
        logger.info(f"Bot @{me.username} is starting long-polling...")
        await dp.start_polling(bot)
    except Exception as e:
        logger.error(f"Failed to start Telegram Bot: {e}")

async def stop_bot():
    if bot:
        logger.info("Stopping Telegram Bot...")
        await bot.session.close()
