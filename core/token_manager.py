"""
Multi-Token Manager for VK API
Handles token rotation, rate limiting, and automatic recovery from API errors
"""
import time
import logging
from typing import List, Optional, Dict
from datetime import datetime, timedelta
from threading import Lock


logger = logging.getLogger(__name__)


class TokenStatus:
    """Represents the status of a single VK token"""

    def __init__(self, token: str):
        self.token = token
        self.is_frozen = False
        self.frozen_until: Optional[datetime] = None
        self.error_count = 0
        self.is_dead = False  # True = token is expired/invalid (error 5)
        self.last_used: Optional[datetime] = None
        self.total_requests = 0

    def freeze(self, minutes: int):
        """Freeze token for specified minutes"""
        self.is_frozen = True
        self.frozen_until = datetime.now() + timedelta(minutes=minutes)
        self.error_count += 1
        logger.warning(
            f"Token {self.get_masked_token()} frozen until {self.frozen_until.strftime('%H:%M:%S')} "
            f"(error count: {self.error_count})"
        )

    def unfreeze(self):
        """Unfreeze token if freeze period has passed"""
        if self.is_frozen and self.frozen_until and datetime.now() >= self.frozen_until:
            self.is_frozen = False
            self.frozen_until = None
            logger.info(f"Token {self.get_masked_token()} unfrozen and ready to use")
            return True
        return False

    def is_available(self) -> bool:
        """Check if token is available for use"""
        if self.is_dead:
            return False
        if not self.is_frozen:
            return True
        return self.unfreeze()

    def mark_used(self):
        """Mark token as used"""
        self.last_used = datetime.now()
        self.total_requests += 1

    def get_masked_token(self) -> str:
        """Get masked version of token for logging"""
        if len(self.token) > 20:
            return f"{self.token[:10]}...{self.token[-6:]}"
        return "***"


class TokenManager:
    """
    Manages a pool of VK API tokens with automatic rotation and error handling

    Features:
    - Automatic token rotation on rate limit errors
    - Token freezing on errors (29, 9, captcha)
    - Round-robin distribution for load balancing
    - Thread-safe operations
    """

    # VK API error codes that trigger token freeze
    RATE_LIMIT_ERRORS = {
        5: "Access token expired",
        6: "Too many requests per second",
        9: "Flood control",
        29: "Rate limit reached",
        14: "Captcha needed"
    }

    def __init__(self, tokens: List[str], freeze_minutes: int = 10):
        """
        Initialize token manager

        Args:
            tokens: List of VK API tokens
            freeze_minutes: How long to freeze token after error
        """
        if not tokens:
            raise ValueError("At least one token is required")

        self.tokens = [TokenStatus(token) for token in tokens]
        self.freeze_minutes = freeze_minutes
        self.current_index = 0
        self.lock = Lock()

        logger.info(f"TokenManager initialized with {len(self.tokens)} tokens")

    def get_token(self) -> str:
        """
        Get next available token from pool.
        If all tokens are frozen, sleep until the earliest one unfreezes.

        Returns:
            Active VK API token

        Raises:
            RuntimeError: If all tokens are dead
        """
        while True:
            with self.lock:
                # 1. Filter out dead tokens
                live_tokens = [t for t in self.tokens if not t.is_dead]
                if not live_tokens:
                    raise RuntimeError(
                        "All VK tokens in the pool are dead/invalid. Please check your config/.env file."
                    )

                # 2. Try to find an available token
                for _ in range(len(self.tokens)):
                    token_status = self.tokens[self.current_index]
                    self.current_index = (self.current_index + 1) % len(self.tokens)

                    if token_status.is_dead:
                        continue
                    if token_status.is_available():
                        token_status.mark_used()
                        return token_status.token

                # 3. If all live tokens are frozen, find the one that will unfreeze earliest
                earliest_token = None
                min_remaining = None

                for t in live_tokens:
                    if t.is_frozen and t.frozen_until:
                        remaining = (t.frozen_until - datetime.now()).total_seconds()
                        if min_remaining is None or remaining < min_remaining:
                            min_remaining = remaining
                            earliest_token = t

                if earliest_token and min_remaining and min_remaining > 0:
                    logger.warning(
                        f"All VK tokens are frozen. Earliest unfreeze: {earliest_token.get_masked_token()} "
                        f"in {int(min_remaining)} seconds. Sleeping..."
                    )
                    sleep_time = min_remaining
                else:
                    logger.warning("All tokens frozen. Sleeping for 10 seconds...")
                    sleep_time = 10

            # Sleep outside of the lock to allow status checks and other threads to run
            time.sleep(max(0.5, sleep_time))

    def report_error(self, token: str, error_code: int, error_msg: str = ""):
        """
        Report API error for a token

        Args:
            token: Token that caused the error
            error_code: VK API error code
            error_msg: Error message
        """
        with self.lock:
            # Find token in pool
            token_status = None
            for ts in self.tokens:
                if ts.token == token:
                    token_status = ts
                    break

            if not token_status:
                logger.warning(f"Unknown token reported error: {error_code}")
                return

            if error_code == 5:
                token_status.is_dead = True
                logger.error(f"Token {token_status.get_masked_token()} is DEAD (expired or invalid).")
            elif error_code == 9:
                # Flood Control: freeze for 30 minutes
                token_status.freeze(30)
                logger.warning(f"Token {token_status.get_masked_token()} hit Flood Control (error 9). Frozen for 30 mins.")
            elif error_code == 29:
                # Rate limit reached (daily limit): freeze for 60 minutes
                token_status.freeze(60)
                logger.warning(f"Token {token_status.get_masked_token()} hit Rate Limit (error 29). Frozen for 60 mins.")
            elif error_code == 6:
                # Too many requests per second: freeze for 1 minute
                token_status.freeze(1)
                logger.warning(f"Token {token_status.get_masked_token()} hit Too Many Requests (error 6). Frozen for 1 min.")
            elif error_code == 14:
                # Captcha: freeze for 60 minutes
                token_status.freeze(60)
                logger.warning(f"Token {token_status.get_masked_token()} hit Captcha (error 14). Frozen for 60 mins.")
            elif error_code in self.RATE_LIMIT_ERRORS:
                token_status.freeze(self.freeze_minutes)
            else:
                logger.error(f"API error {error_code}: {error_msg}")

    def report_success(self, token: str):
        """
        Report successful API call (optional, for statistics)

        Args:
            token: Token that succeeded
        """
        pass

    def get_status(self) -> Dict:
        """
        Get current status of all tokens

        Returns:
            Dictionary with token statistics
        """
        with self.lock:
            available = sum(1 for t in self.tokens if t.is_available())
            frozen = len(self.tokens) - available
            total_requests = sum(t.total_requests for t in self.tokens)

            return {
                'total_tokens': len(self.tokens),
                'available': available,
                'frozen': frozen,
                'flood_control': sum(1 for t in self.tokens if not t.is_dead and t.is_frozen and t.frozen_until),  # estimate
                'total_requests': total_requests,
                'tokens': [
                    {
                        'masked': t.get_masked_token(),
                        'available': t.is_available(),
                        'requests': t.total_requests,
                        'errors': t.error_count,
                        'flood_control': False, # legacy key
                        'frozen_until': t.frozen_until.strftime('%H:%M:%S') if t.frozen_until else None,
                        'is_dead': t.is_dead
                    }
                    for t in self.tokens
                ]
            }

    def _log_status(self):
        """Log current status of token pool"""
        status = self.get_status()
        logger.error(
            f"Token pool status: {status['available']}/{status['total_tokens']} available, "
            f"{status['frozen']} frozen"
        )
        for i, token_info in enumerate(status['tokens']):
            if token_info['is_dead']:
                logger.error(f"  Token #{i+1}: DEAD (expired or invalid)")
            elif not token_info['available']:
                logger.error(
                    f"  Token #{i+1}: frozen until {token_info['frozen_until']}"
                )

    def reset_all(self):
        """Reset all tokens (unfreeze all, clear flood control)"""
        with self.lock:
            for token_status in self.tokens:
                token_status.is_frozen = False
                token_status.frozen_until = None
                token_status.is_dead = False
            logger.info("All tokens have been reset")
