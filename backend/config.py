from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str
    openai_base_url: str | None = None
    database_url: str = "sqlite:///./data/ai_gf.db"
    openai_model: str = "gemini-2.5-flash"
    stt_model: str = "gemini-2.5-flash"
    openai_embedding_model: str = "gemini-embedding-001"
    tts_model: str = "gemini-2.5-flash-preview-tts"
    tts_voice: str = "Aoede"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000

    @property
    def data_dir(self) -> Path:
        return Path("data")

    @property
    def chroma_dir(self) -> str:
        return str(self.data_dir / "chroma_db")


settings = Settings()
