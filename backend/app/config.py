"""Settings, all from environment variables."""
from __future__ import annotations

from pydantic import SecretStr
from pydantic_settings import BaseSettings
from sqlalchemy import URL


class Settings(BaseSettings):
    db_host: str = "127.0.0.1"
    db_port: int = 5432
    db_user: str = "simulora"
    db_password: SecretStr = SecretStr("")
    db_name: str = "simulora"
    # Only for `app.migrate`, which runs as the owner of the database: the password it gives the restricted role.
    app_db_password: SecretStr = SecretStr("")

    # Where people open the app. With https, sign-in cookies are only sent over https.
    public_url: str = "http://localhost:8080"

    # Encrypts stored model keys. Without it, keys can only come from the environment.
    secret_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    anthropic_api_key: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")

    def url(self, driver: str = "postgresql+asyncpg") -> URL:
        return URL.create(driver, username=self.db_user, password=self.db_password.get_secret_value() or None,
                          host=self.db_host, port=self.db_port, database=self.db_name)

    def asyncpg_args(self) -> dict:
        return {"host": self.db_host, "port": self.db_port, "user": self.db_user,
                "password": self.db_password.get_secret_value() or None, "database": self.db_name}
