from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    fixtures_dir: Path = Path("synthetic/fixtures/historic")
    cdp_replay_fixtures_dir: Path = Path("synthetic/fixtures/cdp")
    stream_injection_default: bool = False
    trino_host: str | None = None
    trino_port: int = 443
    trino_user: str = ""
    trino_password: str = ""
    trino_auth: str = "basic"
    trino_jwt: str = ""
    trino_catalog: str = "iceberg"
    trino_schema: str = "fraud"
    trino_http_scheme: str = "https"
    trino_verify_ssl: bool = True
    trino_auto_create_audit: bool = True

    def trino_enabled(self) -> bool:
        return bool((self.trino_host or "").strip())


settings = Settings()
