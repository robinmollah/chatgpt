# Autotrader Backend

FastAPI backend with Postgres, SQLAlchemy (Async), and Alembic.

## Prerequisites
- Docker & Docker Compose
- Python 3.12+
- Poetry

## Getting Started

1.  **Clone the repository**:
    ```bash
    git clone <repo-url>
    cd autotrader-backend
    ```

2.  **Set up the environment**:
    ```bash
    poetry install
    cp .env.example .env
    ```
    *Note: Fill in your credentials in the `.env` file.*

3.  **Local Development Workflow**:
    For fast development with hot-reloading, we use a hybrid approach where the database runs in Docker, but the app runs locally on your machine.
    
    First, ensure you have a `.env.local` file to override the Docker networking:
    ```bash
    echo "POSTGRES_SERVER=localhost\nREDIS_SERVER=localhost" > .env.local
    ```

    Then, start the environment using the provided script:
    ```bash
    ./run_dev.sh
    ```
    This script will spin up Postgres and Redis in the background via Docker, and launch the FastAPI app locally with Uvicorn.

    To run a separate Binance testnet backend locally, use:
    ```bash
    cp .env.testnet.example .env.testnet
    # add your Binance Futures testnet API key/secret
    ./run_testnet.sh
    ```
    This always starts on `http://127.0.0.1:8001` by default so it does not collide with the normal UI/backend pairing on port `8000`.
    It also creates and uses a separate PostgreSQL role and schema inside the same `autotrader` database, then runs Alembic migrations into that testnet schema automatically.
    For Binance Futures, this launcher now uses CCXT Demo Trading mode rather than the deprecated Futures sandbox.

4.  **Run migrations** (while local DB is running):
    ```bash
    export PYTHONPATH=src
    poetry run alembic upgrade head
    ```

5.  **Production Deployment**:
    To run the entire stack inside Docker (e.g., on a server):
    ```bash
    docker-compose up -d --build
    ```
    If you also want a Dockerized testnet backend on a dedicated port, start `app-testnet` and use port `8001`.

## Telegram Bot Integration
This project includes a built-in Telegram Bot for managing trades and requesting AI analysis. 
To enable it:
1. Add your bot token: `TELEGRAM_BOT_TOKEN=your_token` in `.env`.
2. Restrict access to your account: `TELEGRAM_CHAT_IDS=12345678` (comma-separated list of allowed user IDs).
The bot runs automatically as a background task within the FastAPI lifespan when the server starts.

## API Documentation
- Swagger UI: [http://localhost:8000/docs](http://localhost:8000/docs)
- ReDoc: [http://localhost:8000/redoc](http://localhost:8000/redoc)
- Testnet Swagger UI: [http://localhost:8001/docs](http://localhost:8001/docs)

## Testing
```bash
pytest
```

## Structure
- `src/app/api`: Route handlers.
- `src/app/core`: Configuration and security.
- `src/app/db`: Database connection and session management.
- `src/app/models`: SQLAlchemy models.
- `src/app/schemas`: Pydantic schemas.
- `alembic`: Database migrations.
