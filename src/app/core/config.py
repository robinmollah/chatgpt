from typing import Any, List, Optional, Union

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Autotrader API"
    API_V1_STR: str = "/api/v1"
    APP_HOST: str = "127.0.0.1"
    APP_PORT: int = 8000

    # BINANCE
    BINANCE_API_KEY: Optional[str] = None
    BINANCE_API_SECRET: Optional[str] = None
    BINANCE_USE_TESTNET: bool = False
    BINANCE_REST_MIN_INTERVAL_MS: int = 500
    BINANCE_SHORT_CACHE_TTL_MS: int = 1000
    BINANCE_WS_RECONNECT_MIN_INTERVAL_MS: int = 5000
    BINANCE_MARKET_MODE: str = "futures"  # futures | spot

    # POSTGRES
    POSTGRES_SERVER: str = "localhost"
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    POSTGRES_DB: str = "autotrader"
    POSTGRES_PORT: int = 5432
    POSTGRES_SCHEMA: str = "public"

    # REDIS
    REDIS_SERVER: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_TTL: int = 60  # Default 60 seconds

    # BUGSINK / SENTRY
    SENTRY_ENABLED: bool = False
    SENTRY_DSN: Optional[str] = None

    # OPENAI CODEX
    OPENAI_CODEX_CLIENT_ID: str = "app_EMoamEEZ73f0CkXaXp7hrann"
    OPENAI_CODEX_AUTH_URL: str = "https://auth.openai.com/oauth/authorize"
    OPENAI_CODEX_TOKEN_URL: str = "https://auth.openai.com/oauth/token"
    OPENAI_CODEX_REDIRECT_URI: str = "http://localhost:1455/auth/callback"
    OPENAI_CODEX_CALLBACK_BIND_HOST: str = "127.0.0.1"
    OPENAI_CODEX_CALLBACK_PORT: int = 1455
    OPENAI_CODEX_CONFIG_DIR: str = "~/.chatgpt-cli"
    OPENAI_CODEX_REDIS_AUTH_KEY: str = "autotrader:chatgpt:oauth"
    OPENAI_CODEX_API_URL: str = "https://chatgpt.com/backend-api/codex/responses"
    OPENAI_CODEX_DEFAULT_MODEL: str = "gpt-5.3-codex"

    # TELEGRAM BOT
    TELEGRAM_BOT_TOKEN: Optional[str] = None
    TELEGRAM_CHAT_IDS: Union[List[str], str] = []

    @field_validator("TELEGRAM_CHAT_IDS", mode="before")
    @classmethod
    def parse_chat_ids(cls, v: Any) -> List[str]:
        if isinstance(v, str):
            if not v.strip():
                return []
            return [x.strip() for x in v.split(",") if x.strip()]
        return v or []

    @field_validator("BINANCE_MARKET_MODE", mode="before")
    @classmethod
    def parse_binance_market_mode(cls, v: Any) -> str:
        mode = str(v or "futures").strip().lower()
        if mode not in {"futures", "spot"}:
            raise ValueError("BINANCE_MARKET_MODE must be either 'futures' or 'spot'")
        return mode

    @property
    def SQLALCHEMY_DATABASE_URI(self) -> str:
        return f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"

    model_config = SettingsConfigDict(
        case_sensitive=True, 
        env_file=(".env.local", ".env"), 
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
