"""
Configuration loader from .env file
Centralizes all settings for database, VK API, and parser parameters
"""
import os
import json
from typing import List
from pathlib import Path
from dotenv import load_dotenv


class Config:
    """Application configuration loaded from settings.json and .env file"""

    def __init__(self):
        # Load .env from config directory
        env_path = Path(__file__).parent.parent / 'config' / '.env'
        load_dotenv(env_path)

        # Load settings.json from config directory
        settings_path = Path(__file__).parent.parent / 'config' / 'settings.json'
        settings = {}
        if settings_path.exists():
            try:
                with open(settings_path, 'r', encoding='utf-8') as f:
                    settings = json.load(f)
            except Exception as e:
                print(f"Warning: Failed to load settings.json: {e}")

        def get_val(key: str, default):
            val = os.getenv(key)
            if val is not None:
                return val
            return settings.get(key, default)

        # VK API Configuration
        self.vk_tokens: List[str] = self._parse_tokens(os.getenv('VK_TOKENS', ''))
        self.vk_api_version: str = str(get_val('VK_API_VERSION', '5.131'))
        self.vk_request_timeout: int = int(get_val('VK_REQUEST_TIMEOUT', 120))
        self.vk_default_sleep: float = float(get_val('VK_DEFAULT_SLEEP', 0.35))
        self.vk_error_sleep: float = float(get_val('VK_ERROR_SLEEP', 2.0))
        self.vk_token_freeze_minutes: int = int(get_val('VK_TOKEN_FREEZE_MINUTES', 10))

        # Database Configuration
        self.db_host: str = str(get_val('DB_HOST', 'localhost'))
        self.db_port: int = int(get_val('DB_PORT', 5432))
        self.db_user: str = str(get_val('DB_USER', 'postgres'))
        self.db_password: str = os.getenv('DB_PASSWORD', '')
        self.db_name: str = str(get_val('DB_NAME', 'vk_posts'))
        self.db_schema: str = str(get_val('DB_SCHEMA', 'clustering_article'))

        # Parser Settings
        self.posts_days_to_scrape: int = int(get_val('POSTS_DAYS_TO_SCRAPE', 183))
        self.batch_size_db: int = int(get_val('BATCH_SIZE_DB', 5000))
        self.batch_size_users_execute: int = int(get_val('BATCH_SIZE_USERS_EXECUTE', 2500))
        self.batch_size_posts_execute: int = int(get_val('BATCH_SIZE_POSTS_EXECUTE', 5))
        self.max_posts_per_group: int = int(get_val('MAX_POSTS_PER_GROUP', 50000))
        self.max_posts_per_user: int = int(get_val('MAX_POSTS_PER_USER', 100))

        # Members Collection Settings
        self.members_ratio_threshold: float = float(get_val('MEMBERS_RATIO_THRESHOLD', 1.5))

        # Logging
        self.log_level: str = str(get_val('LOG_LEVEL', 'INFO'))
        self.log_file: str = str(get_val('LOG_FILE', 'data/parser.log'))

        # Gemini API Configuration
        self.gemini_api_key: str = os.getenv('GEMINI_API_KEY', '')

        # Validation
        self._validate()

    def _parse_tokens(self, tokens_str: str) -> List[str]:
        """Parse comma-separated tokens from env variable"""
        if not tokens_str:
            return []
        return [t.strip() for t in tokens_str.split(',') if t.strip()]

    def _validate(self):
        """Validate critical configuration"""
        if not self.vk_tokens:
            raise ValueError(
                "No VK tokens found in .env file. "
                "Please set VK_TOKENS variable with at least one token."
            )

        if not self.db_password:
            raise ValueError("DB_PASSWORD is required in .env file")

        if len(self.vk_tokens) < 2:
            print("Warning: Only 1 VK token configured. "
                  "Consider adding more tokens to avoid rate limits.")

    def get_db_connection_string(self) -> str:
        """Get PostgreSQL connection string"""
        return (
            f"postgresql://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    def __repr__(self) -> str:
        return (
            f"Config(tokens={len(self.vk_tokens)}, "
            f"db={self.db_host}:{self.db_port}/{self.db_name})"
        )


# Global config instance
config = Config()
