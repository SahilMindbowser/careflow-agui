from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="../../.env", extra="ignore")

    database_url: str = "postgresql+asyncpg://careflow:careflow@localhost:5432/careflow"
    cors_origin: str = "http://localhost:3000"
    embedding_dim: int = 1536
    embedding_model: str = "openai/text-embedding-3-small"
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"


settings = Settings()
