from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="../../.env", extra="ignore")

    openrouter_api_key: str = ""
    openrouter_model: str = "meta-llama/llama-3.3-70b-instruct:free"
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    core_api_url: str = "http://localhost:8001"
    cors_origin: str = "http://localhost:3000"
    llm_timeout_s: float = 60.0  # max silence between streamed chunks
    llm_max_retries: int = 2  # transient network errors and rate limits only
    max_iterations: int = 8  # LLM turns per run
    model_check_on_startup: bool = True


settings = Settings()
