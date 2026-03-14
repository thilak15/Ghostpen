from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    # Google AI
    gemini_api_key: str = Field(default="")

    # Database
    database_url: str = Field(default="postgresql+asyncpg://postgres:postgres@localhost:5432/social_ai")

    # Instagram
    instagram_access_token: str = Field(default="")
    instagram_business_account_id: str = Field(default="")

    # Dev.to
    devto_api_key: str = Field(default="")

    # Telegram
    telegram_bot_token: str = Field(default="")
    telegram_chat_id: str = Field(default="")

    # Email
    sendgrid_api_key: str = Field(default="")
    notification_email: str = Field(default="")

    # Reddit
    reddit_client_id: str = Field(default="")
    reddit_client_secret: str = Field(default="")
    reddit_user_agent: str = Field(default="social-ai-poster/1.0")

    # Cloudinary
    cloudinary_cloud_name: str = Field(default="")
    cloudinary_api_key: str = Field(default="")
    cloudinary_api_secret: str = Field(default="")

    # Optional
    semantic_scholar_api_key: str = Field(default="")
    product_hunt_api_token: str = Field(default="")

    # App
    log_level: str = Field(default="INFO")
    posting_timezone: str = Field(default="UTC")
    approval_timeout_hours: int = Field(default=24)

    @property
    def gemini_model(self) -> str:
        return "gemini-2.5-flash"

    @property
    def imagen_model(self) -> str:
        return "imagen-3.0-generate-002"


settings = Settings()
