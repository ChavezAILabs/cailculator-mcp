"""
Configuration Management for CAILculator MCP
"""

import os
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(env_prefix="CAILCULATOR_", env_file=".env", case_sensitive=False)

    # API Key (set by user in MCP client config)
    api_key: str = ""

    # Auth server endpoint
    auth_endpoint: str = "https://cailculator-mcp-production.up.railway.app/validate"

    # Active domain profile for this session (CAILCULATOR_PROFILE). Empty means the
    # plan's default profile. A profile whose manifest has a "tools" list limits the
    # session to those tools (see plans.py).
    profile: str = ""

    # Development/testing flags
    enable_dev_mode: bool = False
    enable_offline_fallback: bool = False  # Fail closed by default; set True for local dev

    # Logging
    log_level: str = "INFO"


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance (singleton pattern)."""
    return Settings()
