from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_env: str = "dev"
    log_level: str = "INFO"
    secret_key: str = "change-me"
    access_token_minutes: int = 480
    auth_allowed_domains: str = ""   # comma-separated, empty = any domain
    admin_emails: str = ""           # comma-separated; these accounts get the IT-admin role
    chat_rate_per_minute: int = 20
    ticket_provider: str = "postgres"
    it_notify_email: str = ""
    slack_webhook_url: str = ""
    cors_origins: str = "http://localhost:3000"

    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model_main: str = ""
    llm_model_small: str = ""
    llm_max_retries: int = 6   # provider 429/5xx retries (the SDK honors Retry-After)


    pinecone_api_key: str = ""
    pinecone_index: str = "northstar-it-kb"
    pinecone_namespace: str = "kb-v1"
    pinecone_cloud: str = "aws"
    pinecone_region: str = "us-east-1"

    rerank_model: str = "bge-reranker-v2-m3"
    kb_search_top_k: int = 10
    kb_rerank_top_n: int = 4
    kb_min_rerank_score: float = 0.35  # below this the KB is considered not to cover the question

    tavily_api_key: str = ""
    web_allowed_domains: str = ""

    database_url: str = ""
    redis_url: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
