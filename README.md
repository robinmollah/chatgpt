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
    ```

3.  **Start the database**:
    ```bash
    docker-compose up -d db
    ```

4.  **Run migrations**:
    ```bash
    export PYTHONPATH=src
    poetry run alembic upgrade head
    ```

5.  **Run the application**:
    ```bash
    docker-compose up -d app
    ```
    Or locally:
    ```bash
    export PYTHONPATH=src
    poetry run uvicorn app.main:app --reload
    ```

## API Documentation
- Swagger UI: [http://localhost:8000/docs](http://localhost:8000/docs)
- ReDoc: [http://localhost:8000/redoc](http://localhost:8000/redoc)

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
