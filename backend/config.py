"""Environment-driven application settings."""

from pathlib import Path

from pydantic import Field, PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Environment variables take precedence over the optional root .env file."""

    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    storage_dir: Path = ROOT / "storage"
    database_url: str | None = None
    max_upload_bytes: PositiveInt = 20 * 1024 * 1024
    llm_provider: str = "mock"
    llm_model: str = "mock"
    eval_judge_model: str = "Qwen/Qwen2.5-0.5B-Instruct"
    embedding_model: str = "BAAI/bge-m3"
    qa_top_k: PositiveInt = 8
    qa_threshold: float = Field(0.55, ge=0, le=1)
    ocr_warning_threshold: float = Field(0.97, ge=0, le=1)
    checklists: dict[str, list[str]] = {"service_agreement": [
        "governing law", "termination notice", "liability cap", "payment terms",
        "confidentiality", "dispute resolution",
    ]}
