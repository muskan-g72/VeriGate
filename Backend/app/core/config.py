from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIRECTORY = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "VeriGate API"
    app_version: str = "0.1.0"
    database_url: str
    auth_secret_key: str
    access_token_expire_minutes: int = 30
    password_reset_token_expire_minutes: int = 20
    frontend_url: str = "http://localhost:5173"
    backend_url: str = "http://localhost:8000"
    webhook_base_url: str | None = None
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_use_tls: bool = True
    emails_from: str = "noreply@verigate.com"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-1.5-flash"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    ai_max_input_chars: int = 16000
    razorpay_key_id: str | None = None
    razorpay_key_secret: str | None = None
    razorpay_webhook_secret: str | None = None
    razorpay_plan_id: str | None = None
    github_webhook_secret: str | None = None
    github_token: str | None = None
    github_api_url: str = "https://api.github.com"
    google_client_id: str | None = None
    google_client_secret: str | None = None
    github_client_id: str | None = None
    github_client_secret: str | None = None
    oauth_redirect_base: str | None = None

    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIRECTORY / ".env", BACKEND_DIRECTORY.parent / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
