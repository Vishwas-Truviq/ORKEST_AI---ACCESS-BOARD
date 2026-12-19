from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(_ENV_FILE), env_file_encoding="utf-8", extra="ignore")

    database_url: str = ""
    supabase_url: str = ""
    supabase_jwt_secret: str = ""
    admin_emails: str = ""
    access_code_pepper: str = ""
    cors_origins: str = "http://localhost:3000"
    rate_limit_per_minute: int = 10
    rate_limit_fail_limit: int = 5
    rate_limit_lock_seconds: int = 900
    trust_proxy: bool = False
    # Activation rate limits are counted inside each API process. With more than one replica the effective quota
    # is limit x replicas unless an ingress-level shared limit exists. Declare the replica count so a multi-replica
    # deployment is a conscious decision; see README "Replicas and rate limits".
    expected_replicas: int = 1
    allow_process_local_rate_limit: bool = False
    trusted_proxy_ips: str = ""
    distribution_service_token: str = ""
    distribution_service_url: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def admin_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
