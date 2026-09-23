import os
import sys
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _is_frozen() -> bool:
    """True when running from a packaged executable instead of source."""
    return bool(getattr(sys, "frozen", False))


def _bundle_root() -> Path:
    """Directory holding packaged read-only assets such as the built web app."""
    if not _is_frozen():
        return PROJECT_ROOT
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(sys.executable).resolve().parent / "_internal"


def _app_root() -> Path:
    """Directory holding writable data when the app is shipped as a folder."""
    override = os.environ.get("AI_PAPER_READER_DATA_ROOT")
    if override:
        return Path(override)
    if _is_frozen():
        return Path(sys.executable).resolve().parent
    return PROJECT_ROOT


def _env_files() -> tuple[Path, ...]:
    if _is_frozen():
        return (_app_root() / ".env",)
    return (PROJECT_ROOT / ".env",)


class Settings(BaseSettings):
    app_name: str = "AI Paper Reader"
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    api_prefix: str = "/api"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    data_root: Path = Path("./data")
    paper_storage_dir: Path = Path("./data/papers")
    database_url: str = "sqlite:///./data/database/ai_paper_reader.db"
    vector_db_dir: Path = Path("./data/vector_db")
    max_pdf_size_mb: int = 100
    min_page_text_chars: int = 20
    chunk_size_chars: int = 1200
    chunk_overlap_chars: int = 200
    chunk_min_chars: int = 80
    embedding_batch_size: int = 16
    retrieval_default_top_k: int = 5
    rag_max_context_chars: int = 12_000

    llm_provider: str = "openai_compatible"
    llm_model: str = "deepseek-flash"
    llm_base_url: str = "https://api.deepseek.com"
    llm_api_key: SecretStr = SecretStr("")
    llm_timeout_seconds: float = 120.0

    translation_provider: str = "ollama"
    translation_model: str = "qwen3.5:4b"
    translation_base_url: str = "http://127.0.0.1:11434"
    translation_api_key: SecretStr = SecretStr("")
    translation_timeout_seconds: float = 120.0
    translation_think: bool = False

    embedding_provider: str = "ollama"
    embedding_model: str = "qwen3-embedding:0.6b"
    embedding_base_url: str = "http://127.0.0.1:11434"
    embedding_api_key: SecretStr = SecretStr("")
    embedding_timeout_seconds: float = 120.0
    retrieval_query_instruction: str = ""

    model_config = SettingsConfigDict(
        env_file=_env_files(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def frontend_dist_path(self) -> Path:
        """Built web app served by the backend when it is packaged together."""
        override = os.environ.get("AI_PAPER_READER_WEB_DIR")
        if override:
            return Path(override)
        return _bundle_root() / "web"

    @property
    def paper_storage_path(self) -> Path:
        return self._project_path(self.paper_storage_dir)

    @property
    def resolved_database_url(self) -> str:
        prefix = "sqlite:///./"
        if self.database_url.startswith(prefix):
            relative_path = self.database_url.removeprefix(prefix)
            database_path = (_app_root() / relative_path).resolve()
            return f"sqlite:///{database_path.as_posix()}"
        return self.database_url

    @staticmethod
    def _project_path(path: Path) -> Path:
        return path if path.is_absolute() else (_app_root() / path).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
