from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")

    app_env: str = "development"
    mongo_uri: str = "mongodb://127.0.0.1:27017/mediconnect"
    mongo_database: str = "mediconnect"
    jwt_secret: str = "local-development-secret-change-before-deploying-7b6c1a8e"
    jwt_algorithm: str = "HS256"
    jwt_expiry_minutes: int = 60 * 24 * 14
    cookie_secure: bool = False
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"
    seed_demo_data: bool = True
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "MediConnect <notifications@localhost>"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def validate_deployment_settings(self) -> None:
        if self.app_env.lower() == "production":
            if self.jwt_secret.startswith(("local-development-", "replace-this")) or len(self.jwt_secret) < 32:
                raise ValueError("Set a unique JWT_SECRET of at least 32 characters in production.")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true when APP_ENV=production.")


settings = Settings()