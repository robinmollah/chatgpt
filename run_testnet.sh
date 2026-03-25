#!/bin/bash

if [ ! -f .env.testnet ]; then
  echo "Missing .env.testnet."
  echo "Create it first, for example: cp .env.testnet.example .env.testnet"
  exit 1
fi

# Ensure background services are running
echo "Starting database and redis containers in the background..."
docker compose up -d db redis

echo "Starting local FastAPI server against Binance demo trading..."
set -a
. ./.env.testnet
set +a

export PYTHONPATH=src
export POSTGRES_SERVER=localhost
export REDIS_SERVER=localhost
export SENTRY_DSN="${SENTRY_DSN:-http://0e2a5c9f95214f2c8bffc62ef46216c6@localhost:8080/1}"
export APP_HOST="${APP_HOST:-127.0.0.1}"
export APP_PORT="${APP_PORT:-8001}"
export BINANCE_USE_TESTNET=true

./scripts/ensure_testnet_db.sh
poetry run alembic upgrade head

poetry run uvicorn app.main:app --reload --host "$APP_HOST" --port "$APP_PORT"
