import asyncio
import logging
from datetime import datetime
from typing import Dict, List, Optional

from aiogram import Bot, Dispatcher, types
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command

from app.bot.alert_worker import monitor_database_alerts
from app.core.config import settings
from sqlalchemy import delete, select
from app.db.session import SessionLocal
from app.models.telegram_report import TelegramReport
from app.schemas.position import Position
from app.services.chatgpt import chatgpt_service
from app.services.crypto import crypto_service

logger = logging.getLogger(__name__)

bot: Bot | None = None
dp = Dispatcher()
report_tasks: Dict[str, asyncio.Task] = {}
report_message_ids: Dict[str, int] = {}
ws_monitor_task: asyncio.Task | None = None
db_alert_monitor_task: asyncio.Task | None = None

# Track previous state to compute diffs
previous_positions_state: Dict[str, Position] = {}


async def position_change_callback(new_positions: List[Position] | None, error: str | None = None):
    """Called by the WebSocket loop when Binance pushes a position update or throws an error."""
    global previous_positions_state, bot

    if not bot or not settings.TELEGRAM_CHAT_IDS:
        return

    if error:
        for chat_id in settings.TELEGRAM_CHAT_IDS:
            try:
                await bot.send_message(chat_id, error)
            except Exception as e:
                logger.error(f"Failed to send error alert to {chat_id}: {e}")
        return

    if new_positions is None:
        return

    current_state = {p.symbol: p for p in new_positions}
    next_state = dict(current_state)
    current_symbols = set(current_state.keys())
    previous_symbols = set(previous_positions_state.keys())

    # Detect New Positions
    new_symbols = current_symbols - previous_symbols
    for symbol in new_symbols:
        p = current_state[symbol]
        emoji = "🟢" if p.side and p.side.lower() == "long" else "🔴"
        pnl_val = p.unrealizedPnl or 0
        pnl_emoji = "🟩" if pnl_val >= 0 else "🟥"
        message = (
            f"🚀 *NEW POSITION OPENED*\n\n"
            f"{emoji} *{p.symbol}* ({p.leverage}x)\n"
            f"Entry: `{p.entryPrice}`\n"
            f"Size: `{p.contracts}`\n"
            f"PNL: `{pnl_val:.3f}` {pnl_emoji}"
        )
        for chat_id in settings.TELEGRAM_CHAT_IDS:
            try:
                await bot.send_message(chat_id, message)
            except Exception as e:
                logger.error(f"Failed to send new position alert to {chat_id}: {e}")

    # Detect Closed Positions
    closed_symbols = previous_symbols - current_symbols
    for symbol in closed_symbols:
        p = previous_positions_state[symbol]
        try:
            verified_position = await crypto_service.get_active_position(symbol)
        except Exception as e:
            logger.warning(f"Could not verify closed position for {symbol} via Binance REST API: {e}")
            next_state[symbol] = p
            continue

        if verified_position is not None:
            logger.info(f"Skipping close alert for {symbol}: Binance REST API still reports the position as open.")
            next_state[symbol] = verified_position
            continue

        pnl_val = p.unrealizedPnl or 0
        pnl_emoji = "🟩" if pnl_val >= 0 else "🟥"
        message = (
            f"🛑 *POSITION CLOSED*\n\n"
            f"*{p.symbol}* ({p.leverage}x)\n"
            f"Entry: `{p.entryPrice}`\n"
            f"Exit (approx): `{p.markPrice}`\n"
            f"PNL: `{pnl_val:.3f}` {pnl_emoji}"
        )
        for chat_id in settings.TELEGRAM_CHAT_IDS:
            try:
                await bot.send_message(chat_id, message)
            except Exception as e:
                logger.error(f"Failed to send close position alert to {chat_id}: {e}")

    # Update state
    previous_positions_state = next_state


async def send_telegram_notification(message: str):
    """Sends a raw message to all configured TELEGRAM_CHAT_IDS."""
    global bot
    if not bot or not settings.TELEGRAM_CHAT_IDS:
        logger.warning("Bot not initialized or TELEGRAM_CHAT_IDS not configured.")
        return

    for chat_id in settings.TELEGRAM_CHAT_IDS:
        try:
            # Use default parse mode from bot initialization (Markdown)
            await bot.send_message(chat_id, message)
        except Exception as e:
            logger.error(f"Failed to send manual notification to {chat_id}: {e}")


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


async def send_positions_report(chat_id: str, bot_instance: Bot, message_id: int | None = None) -> int | None:
    """Fetches and sends or updates the positions report to a specific chat."""
    try:
        positions = await crypto_service.get_positions(include_orders=True)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if not positions:
            text = f"📊 *Periodic Report:*\nNo active positions.\n\n_Last updated: {timestamp}_"
        else:
            # Sort positions by absolute unrealized PNL descending
            positions.sort(key=lambda p: abs(p.unrealizedPnl or 0), reverse=True)

            response_lines = ["📊 *Periodic Positions Report:*"]
            for p in positions:
                emoji = "🟢" if p.side and p.side.lower() == "long" else "🔴"
                pnl_emoji = "🟩" if (p.unrealizedPnl or 0) > 0 else "🟥"
                response_lines.append(
                    f"{emoji} *{p.symbol}* ({p.leverage}x)\n"
                    f"Entry: {p.entryPrice}\n"
                    f"Mark: {p.markPrice}\n"
                    f"PNL: {(p.unrealizedPnl or 0):.3f} {pnl_emoji}\n"
                    f"Size: {p.contracts}\n"
                )
            response_lines.append(f"\n_Last updated: {timestamp}_")
            text = "\n".join(response_lines)

        if message_id:
            try:
                await bot_instance.edit_message_text(text, chat_id=chat_id, message_id=message_id)
                return message_id
            except TelegramBadRequest as e:
                # If message not modified, ignore it
                if "message is not modified" in str(e).lower():
                    return message_id
                # If message deleted or too old, fallback to sending new message
                logger.warning(f"Could not edit message {message_id} for {chat_id}: {e}")
            except Exception as e:
                logger.error(f"Unexpected error editing message {message_id} for {chat_id}: {e}")

        # Send a new message if no message_id provided or editing failed
        msg = await bot_instance.send_message(chat_id, text)
        return msg.message_id

    except Exception as e:
        logger.error(f"Error fetching periodic positions for {chat_id}: {e}")
        return None


async def periodic_report_worker(chat_id: str, bot_instance: Bot, interval_minutes: float):
    """Background task that sends and updates the report at the specified interval."""
    try:
        # Initial report
        global report_message_ids
        msg_id = await send_positions_report(chat_id, bot_instance)
        report_message_ids[chat_id] = msg_id

        while True:
            await asyncio.sleep(interval_minutes * 60)
            msg_id = await send_positions_report(chat_id, bot_instance, message_id=report_message_ids.get(chat_id))
            if msg_id:
                report_message_ids[chat_id] = msg_id
    except asyncio.CancelledError:
        logger.info(f"Periodic report task cancelled for chat {chat_id}")


@dp.message(Command("start"))
@auth_required
async def cmd_start(message: types.Message, **kwargs):
    logger.info("Handling /start command")
    await message.answer(
        "Welcome to the Autotrader Bot! 🚀\n\n"
        "Available commands:\n"
        "/positions - View active positions\n"
        "/history <N> - View recent closed positions (default 10)\n"
        "/pnl <days> - View daily PNL history (default 7)\n"
        "/balance - Check account balance\n"
        "/analyze <symbol> <timeframe> [limit] - Request AI analysis\n"
        "/chatgpt <prompt> - Chat with AI directly\n"
        "/report <minutes> - Register for periodic positions report (use 0 to stop)\n"
        "/closeall - Emergency market close all positions\n"
    )


@dp.message(Command("report"))
@auth_required
async def cmd_report(message: types.Message, **kwargs):
    logger.info("Handling /report command")
    user_id = str(message.from_user.id)
    args = message.text.split()[1:]

    if not args:
        await message.answer(
            "Usage: `/report <minutes>`\nExample: `/report 30` to get a report every 30 minutes.\nUse `/report 0` to stop."
        )
        return

    try:
        minutes = float(args[0])
    except ValueError:
        await message.answer("⚠️ Please provide a valid number for minutes.")
        return

    # Cancel existing task if any
    if user_id in report_tasks:
        report_tasks[user_id].cancel()
        del report_tasks[user_id]
        if user_id in report_message_ids:
            del report_message_ids[user_id]

    async with SessionLocal() as db:
        if minutes <= 0:
            # Delete from DB
            await db.execute(delete(TelegramReport).where(TelegramReport.chat_id == user_id))
            await db.commit()
            await message.answer("✅ Periodic positions reporting has been stopped.")
            return

        # Upsert in DB
        result = await db.execute(select(TelegramReport).where(TelegramReport.chat_id == user_id))
        report = result.scalar_one_or_none()
        if report:
            report.interval_minutes = minutes
        else:
            report = TelegramReport(chat_id=user_id, interval_minutes=minutes)
            db.add(report)
        await db.commit()

    # Start new task
    task = asyncio.create_task(periodic_report_worker(user_id, bot, minutes))
    report_tasks[user_id] = task

    await message.answer(f"✅ Successfully registered! You will receive a positions report every {minutes} minutes.")


@dp.message(Command("positions"))
@auth_required
async def cmd_positions(message: types.Message, **kwargs):
    logger.info("Handling /positions command")
    try:
        positions = await crypto_service.get_positions(include_orders=True)
        if not positions:
            await message.answer("No active positions.")
            return

        # Sort positions by absolute unrealized PNL descending
        positions.sort(key=lambda p: abs(p.unrealizedPnl or 0), reverse=True)

        response_lines = ["📊 *Active Positions:*"]
        for p in positions:
            emoji = "🟢" if p.side and p.side.lower() == "long" else "🔴"
            pnl_emoji = "🟩" if (p.unrealizedPnl or 0) > 0 else "🟥"
            response_lines.append(
                f"{emoji} *{p.symbol}* ({p.leverage}x)\n"
                f"Entry: {p.entryPrice}\n"
                f"Mark: {p.markPrice}\n"
                f"PNL: {(p.unrealizedPnl or 0):.3f} {pnl_emoji}\n"
                f"Size: {p.contracts}\n"
            )
        await message.answer("\n".join(response_lines))
    except Exception as e:
        logger.error(f"Error fetching positions: {e}")
        await message.answer("⚠️ Error fetching positions.")


@dp.message(Command("history"))
@auth_required
async def cmd_history(message: types.Message, **kwargs):
    logger.info("Handling /history command")
    args = message.text.split()[1:]
    limit = 10
    if args:
        try:
            limit = int(args[0])
            if limit > 50:
                limit = 50
        except ValueError:
            pass

    try:
        history = await crypto_service.get_position_history(limit=limit)
        if not history:
            await message.answer("No recent position history found.")
            return

        response_lines = [f"📜 *Recent Closed Positions (Last {len(history)}):*"]
        total_pnl = 0.0

        from datetime import datetime

        for trade in reversed(
            history
        ):  # Reverse to show newest at bottom if Binance returns oldest first, or just normal depending on sort
            symbol = trade.get("symbol")
            income = float(trade.get("income", 0))
            asset = trade.get("asset", "USDT")
            time_ms = int(trade.get("time", 0))
            date_str = datetime.fromtimestamp(time_ms / 1000).strftime("%Y-%m-%d %H:%M")

            total_pnl += income
            emoji = "🟩" if income > 0 else ("🟥" if income < 0 else "⬜")
            response_lines.append(f"{emoji} *{symbol}* : `{income:.3f} {asset}` ({date_str})")

        summary_emoji = "🟩" if total_pnl > 0 else "🟥"
        response_lines.append(f"\n*Total PNL (Displayed):* `{total_pnl:.3f} USDT` {summary_emoji}")

        await message.answer("\n".join(response_lines))
    except Exception as e:
        logger.error(f"Error fetching history: {e}")
        await message.answer("⚠️ Error fetching history.")


@dp.message(Command("pnl"))
@auth_required
async def cmd_pnl(message: types.Message, **kwargs):
    logger.info("Handling /pnl command")
    args = message.text.split()[1:]
    days = 7
    if args:
        try:
            days = int(args[0])
            if days > 30:
                days = 30
        except ValueError:
            pass

    try:
        daily_pnl = await crypto_service.get_daily_pnl(days=days)
        if not daily_pnl:
            await message.answer("No PNL history found.")
            return

        response_lines = [f"📅 *Daily PNL History (Last {len(daily_pnl)} days):*"]
        total_pnl = 0.0

        for date_str in sorted(daily_pnl.keys(), reverse=False):
            pnl = daily_pnl[date_str]
            total_pnl += pnl
            emoji = "🟩" if pnl > 0 else ("🟥" if pnl < 0 else "⬜")
            response_lines.append(f"{emoji} *{date_str}:* `{pnl:.3f} USDT`")

        summary_emoji = "🟩" if total_pnl > 0 else "🟥"
        response_lines.append(f"\n*Total Period PNL:* `{total_pnl:.3f} USDT` {summary_emoji}")

        await message.answer("\n".join(response_lines))
    except Exception as e:
        logger.error(f"Error fetching daily PNL: {e}")
        await message.answer("⚠️ Error fetching daily PNL.")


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
            f"💰 *Wallet Balance (USDT)*\n\nTotal: `{total:.2f}`\nFree: `{free:.2f}`\nUsed: `{used:.2f}`"
        )
    except Exception as e:
        logger.error(f"Error fetching balance: {e}")
        await message.answer("⚠️ Error fetching balance.")


@dp.message(Command("chatgpt"))
@auth_required
async def cmd_chatgpt(message: types.Message, **kwargs):
    logger.info("Handling /chatgpt command")
    prompt = message.text.replace("/chatgpt", "").strip()
    if not prompt:
        await message.answer("Usage: `/chatgpt <your prompt>`\nExample: `/chatgpt explain bitcoin`")
        return

    status_msg = await message.answer("🤖 ChatGPT is thinking...")

    try:
        response = await chatgpt_service.get_completion(prompt=prompt, disable_history=True)

        if response.error:
            await status_msg.edit_text(f"⚠️ ChatGPT Error: {response.error}")
        else:
            analysis_text = ""
            for item in response.content:
                if item.type == "text":
                    analysis_text += item.text

            if len(analysis_text) > 4096:
                # Telegram has a 4096 character limit per message
                for i in range(0, len(analysis_text), 4096):
                    if i == 0:
                        await status_msg.edit_text(analysis_text[i : i + 4096])
                    else:
                        await message.answer(analysis_text[i : i + 4096])
            else:
                await status_msg.edit_text(analysis_text)

    except Exception as e:
        logger.error(f"Error during ChatGPT completion: {e}")
        await status_msg.edit_text("⚠️ An error occurred while communicating with ChatGPT.")


@dp.message(Command("analyze"))
@auth_required
async def cmd_analyze(message: types.Message, **kwargs):
    logger.info("Handling /analyze command")
    args = message.text.split()[1:]
    if len(args) < 2:
        await message.answer("Usage: `/analyze <symbol> <timeframe> [limit]`\nExample: `/analyze BTC/USDT 1h 50`")
        return

    symbol = args[0]
    timeframe = args[1]
    limit = 50
    if len(args) > 2:
        try:
            limit = int(args[2])
            if limit > 200:
                limit = 200  # Cap to avoid token issues
        except ValueError:
            pass

    status_msg = await message.answer(f"🔍 Analyzing {symbol} on {timeframe} timeframe ({limit} candles)... please wait.")

    try:
        candles = await crypto_service.get_ohlcv(symbol, timeframe, limit=limit)

        # Simple formatting for AI
        data_summary = f"Recent {len(candles)} candles for {symbol} ({timeframe}):\n"
        for c in candles:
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
    global bot, ws_monitor_task, db_alert_monitor_task
    if not settings.TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN is not set. Telegram bot will not start.")
        return

    try:
        # Pre-seed the state so we don't alert on existing positions when starting
        try:
            initial_positions = await crypto_service.get_positions()
            global previous_positions_state
            previous_positions_state = {p.symbol: p for p in initial_positions}
        except Exception as e:
            logger.warning(f"Could not pre-seed positions state: {e}")

        # Start the WebSocket watcher in the background
        ws_monitor_task = asyncio.create_task(crypto_service.watch_positions_loop(position_change_callback))

        bot = Bot(token=settings.TELEGRAM_BOT_TOKEN, default=DefaultBotProperties(parse_mode="Markdown"))

        # Start DB alert monitoring in background
        db_alert_monitor_task = asyncio.create_task(monitor_database_alerts(bot))

        # Resume periodic reports from DB
        async with SessionLocal() as db:
            result = await db.execute(select(TelegramReport))
            active_reports = result.scalars().all()
            for r in active_reports:
                logger.info(f"Resuming periodic report for {r.chat_id} at {r.interval_minutes}m interval")
                task = asyncio.create_task(periodic_report_worker(r.chat_id, bot, r.interval_minutes))
                report_tasks[r.chat_id] = task

        me = await bot.get_me()
        logger.info(f"Bot @{me.username} is starting long-polling...")
        await dp.start_polling(bot)
    except Exception as e:
        logger.error(f"Failed to start Telegram Bot: {e}")


async def stop_bot():
    global ws_monitor_task, db_alert_monitor_task
    if ws_monitor_task:
        ws_monitor_task.cancel()

    if db_alert_monitor_task:
        db_alert_monitor_task.cancel()

    if bot:
        logger.info("Stopping Telegram Bot...")
        await bot.session.close()
