# WebSocket Position Monitoring Plan

This plan outlines the implementation of real-time position monitoring using `ccxt.pro` WebSockets to send instant Telegram notifications for new and closed positions.

## Implementation Steps

### 1. Crypto Service Upgrade (WebSockets)
- **Objective:** Add a dedicated, long-running WebSocket connection manager in `src/app/services/crypto.py`.
- **Action:** Import `ccxt.pro` alongside the standard `ccxt`.
- **Action:** Create a new method `watch_positions_loop(self, callback)` in `CryptoService`.
- **Details:**
    - Initialize a specific `ccxt.pro.binanceusdm` instance dedicated to WebSockets.
    - Implement an `async for` or `while True` loop calling `await exchange.watch_positions()`.
    - This function blocks until Binance pushes a change. When it does, it yields the current active positions list to the provided callback function.
    - Wrap the loop in a robust `try/except` block that catches network disconnects (`ccxt.NetworkError`, `ccxt.ExchangeError`) and automatically reconnects with exponential backoff.

### 2. State Diffing Logic
- **Objective:** Compare the new WebSocket payload against the previous state to detect what exactly changed.
- **Action:** Implement state management (either a local dictionary in the bot or Redis).
- **Details:**
    - When `watch_positions` yields the active positions array, extract the set of symbols (e.g., `current_symbols = {"BTC/USDT"}`).
    - Compare `current_symbols` against `previous_symbols`.
    - `new_symbols = current_symbols - previous_symbols` -> Trigger "New Trade Opened" notification.
    - `closed_symbols = previous_symbols - current_symbols` -> Trigger "Trade Closed" notification.
    - Update `previous_symbols = current_symbols`.

### 3. Telegram Bot Integration
- **Objective:** Connect the WebSocket loop to the Telegram Bot dispatcher.
- **Action:** In `src/app/bot/main.py`, create a `position_change_callback(new_positions)` function.
- **Action:** This function performs the diffing (Step 2) and uses `bot.send_message()` to broadcast to all configured `TELEGRAM_CHAT_IDS`.
    - Format messages cleanly (e.g., "✅ **NEW POSITION**\nSymbol: BTC/USDT\nSide: LONG\nEntry: $65,000").
- **Action:** Update the `start_bot()` initialization function to spawn `watch_positions_loop(position_change_callback)` as an `asyncio.create_task()` background worker alongside the Telegram polling loop.

### 4. Teardown & Cleanup
- **Objective:** Ensure the WebSocket connection is cleanly closed when the FastAPI server stops.
- **Action:** Update `crypto_service.close()` to also close the specific `ccxt.pro` exchange instance.
- **Action:** Ensure the background task is cancelled during the FastAPI `lifespan` shutdown phase.
