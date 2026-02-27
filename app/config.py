"""
Configuration management for the Manufacturing Estimation Gateway Service.
Loads settings from environment variables and .env file.
"""
import logging
from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Gateway
    GATEWAY_PORT: int = 8080
    GATEWAY_HOST: str = "0.0.0.0"

    # Microservice URLs
    SERVICE_2D_URL: str = "http://localhost:8001"
    SERVICE_3D_URL: str = "http://localhost:8000"
    SERVICE_DOCUMENT_URL: str = "http://localhost:8002"

    # Timeouts (seconds)
    SERVICE_TIMEOUT: int = 300        # Per-service request timeout
    GATEWAY_TOTAL_TIMEOUT: int = 600  # Total gateway timeout

    # Retry Logic
    MAX_RETRIES: int = 2
    RETRY_DELAY: int = 5  # seconds between retries

    # Logging
    LOG_LEVEL: str = "INFO"

    model_config = {"env_file": ".env"}


@lru_cache()
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()


settings = get_settings()

# Configure logging based on settings
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
