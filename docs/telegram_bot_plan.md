# Telegram Bot Integration Plan

This document outlines the tasks and features required to integrate a Telegram Bot interface into the Autotrader Backend.

## Implementation Tasks

### 1. Dependency Management
- **Action:** Update `pyproject.toml` to support a Python version range compatible with `aiogram` (e.g., `python = ">=3.12,<3.15"`).
- **Action:** Add `aiogram` to the project dependencies using `poetry add aiogram`.

### 2. Configuration
- **Action:** Add `TELEGRAM_BOT_TOKEN` to `src/app/core/config.py` and the `.env` file.
- **Action:** (Optional) Add `TELEGRAM_CHAT_ID` to restrict the bot's responses to a specific user for security.

### 3. Bot Service Initialization
- **Action:** Create a new directory `src/app/bot/` with a `bot.py` or `main.py` file.
- **Action:** Initialize the `aiogram` Bot and Dispatcher instances using the configured token.

### 4. Command Handlers
- **Action:** Implement asynchronous handlers for core commands:
    - `/start`: Welcome message and instructions.
    - `/positions`: Fetch and format active futures positions using `crypto_service.get_positions()`.
    - `/balance`: Fetch account balance details.
    - `/analyze <symbol> <timeframe>`: Trigger the `ChatGPTService` for a quick market analysis.

### 5. FastAPI Integration
- **Option A (Webhooks):** Set up a FastAPI endpoint (e.g., `POST /webhook/telegram`) to receive updates from Telegram.
- **Option B (Lifespan Task):** Start the `aiogram` long-polling process as a background task within the FastAPI `lifespan` context manager in `src/app/main.py`.

---

## Planned Features

### 1. Real-Time Push Notifications
- **Trade Updates:** Instant messages for order fills, stop-loss triggers, and take-profit executions. Includes real-time PNL and price details.
- **Alert Notifications:** Forward TradingView webhook alerts directly to your Telegram chat.
- **Position Monitoring:** Automatic alerts for new and closed positions with PNL, leverage, and entry/exit price details.

### 2. Portfolio Monitoring
- **On-Demand Summary:** Use `/positions` to see current PNL, entry prices, and margin usage with visual indicators (emojis).
- **Balance Checks:** Quickly view available USDT margin.

### 3. Interactive AI Analysis
- **Quick Analysis:** Request an LLM-powered technical analysis for any symbol and timeframe directly via chat.
- **Trade Suggestions:** The bot can push "AI-suggested" setups for your review.

### 4. Remote Execution & Controls
- **One-Click Approval:** Use Inline Keyboards (buttons) to approve or reject AI-generated trade setups.
- **Emergency Management:** A `/closeall` command to instantly market-close all active futures positions in high-volatility scenarios.
