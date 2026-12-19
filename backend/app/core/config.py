"""Application configuration loaded from environment / .env file."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configurable backend settings.

    Values come from environment variables first, then a `.env` file
    in the backend directory. See `.env.example` for the full list.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- App identity ---
    app_name: str = "CashFlow Copilot"
    app_version: str = "0.1.0"
    environment: str = "development"

    # --- HTTP ---
    host: str = "127.0.0.1"
    port: int = 8000

    # --- Database ---
    database_url: str = "sqlite:///../data/cashflow.db"

    # --- Uploads ---
    upload_dir: str = "../data/uploads"

    # --- Document upload limits ---
    max_document_size_bytes: int = 10 * 1024 * 1024  # 10 MB
    max_original_filename_length: int = 255

    # --- CSV import ---
    max_csv_size_bytes: int = 1_048_576  # 1 MB
    unmatched_payment_threshold_days: int = 7  # used in Sub-step 3.5

    # --- CORS ---
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # --- Ollama (optional AI) ---
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    ollama_timeout_seconds: int = 30

    # --- Tesseract (optional OCR) ---
    tesseract_cmd: str = ""
    tesseract_lang: str = "eng"

    # --- Business rules ---
    required_document_types: str = "invoice,delivery_receipt"

    # ---- Derived helpers ----

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def required_documents_list(self) -> list[str]:
        return [d.strip() for d in self.required_document_types.split(",") if d.strip()]

    @property
    def upload_path(self) -> Path:
        base = Path(__file__).resolve().parent.parent.parent
        path = (base / self.upload_dir).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
