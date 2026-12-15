"""Application settings loaded from environment variables."""

from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for COI Guard."""

    app_name: str = "COI Guard"
    debug: bool = True
    database_url: str = "sqlite:///./coi_guard.db"
    upload_dir: Path = Path("./uploads")

    # Pluggable extractor: "auto" (heuristic + fallback), "heuristic", "openai", "ollama", "ocr"
    extractor_provider: str = "auto"
    openai_api_key: Optional[str] = None
    openai_model: str = "gpt-4o-mini"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2-vision"

    # Optional SMTP settings for automated vendor reminders
    smtp_host: Optional[str] = None
    smtp_port: int = 587
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None
    smtp_from: str = "compliance@example.com"
    public_base_url: str = "http://localhost:8000"

    # Daily expiry-check & automated reminder scheduler
    enable_scheduler: bool = True
    expiry_check_interval_seconds: int = 86400
    reminder_cooldown_days: int = 7

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
