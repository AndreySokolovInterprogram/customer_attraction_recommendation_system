"""
Base parser class
Provides common functionality for all parsers
"""
import logging
from typing import Optional
from datetime import datetime

from core.config import config
from core.db import db, Database
from core.vk_client import VKClient
from core.token_manager import TokenManager
from core.state import StateManager


logger = logging.getLogger(__name__)


class BaseParser:
    """
    Base class for all parsers

    Provides:
    - VK API client with token rotation
    - Database connection
    - State management
    - Common utilities
    """

    def __init__(
        self,
        vk_client: Optional[VKClient] = None,
        database: Optional[Database] = None,
        state_manager: Optional[StateManager] = None,
        test_limit: Optional[int] = None
    ):
        """
        Initialize base parser

        Args:
            vk_client: VK API client (creates new if None)
            database: Database instance (uses global if None)
            state_manager: State manager (uses global if None)
            test_limit: Limit number of items to process (for testing)
        """
        # VK API client
        if vk_client is None:
            token_manager = TokenManager(
                config.vk_tokens,
                config.vk_token_freeze_minutes
            )
            self.vk = VKClient(token_manager)
        else:
            self.vk = vk_client

        # Database
        self.db = database if database is not None else db

        # State manager
        from core.state import state_manager as global_state
        self.state_manager = state_manager if state_manager is not None else global_state

        # Parser name (override in subclasses)
        self.parser_name = self.__class__.__name__.lower()

        # Test mode
        self.test_limit = test_limit
        self.test_mode = test_limit is not None

        # Test mode adjustments for pagination testing
        if self.test_mode:
            logger.warning(f"🧪 TEST MODE: Limited to {test_limit} items")
            # Force smaller batch sizes to test pagination
            self.test_batch_size = 20  # Small batches to force multiple cycles
        else:
            self.test_batch_size = None

        logger.info(f"{self.__class__.__name__} initialized")

    def log(self, message: str, level: str = "info"):
        """
        Log message with parser context

        Args:
            message: Log message
            level: Log level (info, warning, error, debug)
        """
        timestamp = datetime.now().strftime('%H:%M:%S')
        formatted = f"[{timestamp}] [{self.parser_name}] {message}"

        if level == "info":
            logger.info(formatted)
        elif level == "warning":
            logger.warning(formatted)
        elif level == "error":
            logger.error(formatted)
        elif level == "debug":
            logger.debug(formatted)
        else:
            logger.info(formatted)

    def run(self):
        """
        Main parser logic (override in subclasses)
        """
        raise NotImplementedError("Subclasses must implement run() method")

    def __enter__(self):
        """Context manager entry"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        if hasattr(self, 'db') and self.db:
            self.db.close()
