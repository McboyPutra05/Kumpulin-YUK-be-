"""
config.py
---------
Konfigurasi aplikasi menggunakan Pydantic Settings.
Nilai dibaca dari environment variable (Azure App Settings) atau file .env (lokal).
"""

import json
from functools import lru_cache
from typing import List

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_SECRET_KEY = "supersecretkey-ganti-di-production"


class Settings(BaseSettings):
    """
    Kelas utama konfigurasi aplikasi.
    Pydantic akan otomatis memuat variabel dari environment / file .env.
    """

    # --- Informasi Aplikasi ---
    app_name: str = "News Aggregator & Summarizer API"
    app_version: str = "1.0.0"
    app_env: str = "development"
    log_level: str = "INFO"

    # --- MongoDB ---
    # MONGODB_URI (production / Atlas) diutamakan, MONGODB_URL tetap didukung.
    mongodb_url: str = Field(
        default="mongodb://localhost:27017",
        validation_alias=AliasChoices("MONGODB_URI", "MONGODB_URL"),
    )
    mongodb_db_name: str = Field(
        default="news_aggregator",
        validation_alias=AliasChoices("MONGODB_DB_NAME"),
    )

    # --- AI (Gemini) ---
    gemini_api_key: str = ""

    # --- CORS ---
    # ALLOWED_ORIGINS (production) diutamakan, CORS_ORIGINS tetap didukung.
    # Format: comma-separated (https://a.vercel.app,https://b.com) atau JSON list.
    # Jika kosong, fallback ke "*".
    allowed_origins_raw: str = Field(
        default="*",
        validation_alias=AliasChoices("ALLOWED_ORIGINS", "CORS_ORIGINS"),
    )

    # --- Scraper ---
    scraper_min_delay: float = 1.0
    scraper_max_delay: float = 3.0
    scraper_max_retries: int = 3

    # --- Auth (JWT) ---
    secret_key: str = DEFAULT_SECRET_KEY
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7 hari

    # --- Email (SMTP) ---
    smtp_email: str = ""
    smtp_password: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        env_ignore_empty=True,
        extra="ignore",
    )

    @property
    def cors_origins(self) -> List[str]:
        """Parse ALLOWED_ORIGINS menjadi list origin tanpa trailing slash."""
        raw = (self.allowed_origins_raw or "").strip()
        if not raw:
            return ["*"]

        origins: List[str]
        if raw.startswith("["):
            try:
                origins = [str(o) for o in json.loads(raw)]
            except json.JSONDecodeError:
                origins = raw.strip("[]").replace('"', "").split(",")
        else:
            origins = raw.split(",")

        cleaned = [o.strip().rstrip("/") for o in origins if o.strip()]
        return cleaned or ["*"]


@lru_cache()
def get_settings() -> Settings:
    """Mengembalikan instance Settings yang di-cache (Singleton pattern)."""
    return Settings()


# Instance global yang bisa langsung diimpor
settings = get_settings()
