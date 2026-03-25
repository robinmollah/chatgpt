#!/bin/bash

# Ensure background services are running
echo "Starting database and redis containers in the background..."
docker compose up -d db redis

echo "Starting local FastAPI server with hot-reload..."
export PYTHONPATH=src
# Force local connections regardless of global shell exports
export POSTGRES_SERVER=localhost
export REDIS_SERVER=localhost
export SENTRY_DSN="http://0e2a5c9f95214f2c8bffc62ef46216c6@localhost:8080/1"
export POSTGRES_SCHEMA="${POSTGRES_SCHEMA:-public}"
export APP_HOST="${APP_HOST:-127.0.0.1}"
export APP_PORT="${APP_PORT:-8000}"
export BINANCE_USE_TESTNET="${BINANCE_USE_TESTNET:-false}"

poetry run uvicorn app.main:app --reload --host "$APP_HOST" --port "$APP_PORT"
