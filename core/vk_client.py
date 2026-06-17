"""
VK API Client with automatic retry and token rotation
Wraps vk library with intelligent error handling
"""
import time
import logging
import random
from typing import Any, Dict, Optional, Callable
import vk
from vk.exceptions import VkAPIError

from .token_manager import TokenManager
from .config import config


logger = logging.getLogger(__name__)


class CustomVKAPI(vk.API):
    """Custom VK API wrapper to handle errors inside execute batches"""
    def send(self, request):
        result = super().send(request)
        response_or_error = getattr(request, 'response', None)
        if response_or_error and isinstance(response_or_error, dict):
            execute_errors = response_or_error.get('execute_errors', [])
            for error_data in execute_errors:
                error_code = error_data.get('error_code')
                if error_code in (9, 29):
                    raise VkAPIError(error_data)
        return result


class VKClient:
    """
    Enhanced VK API client with token rotation and retry logic

    Features:
    - Automatic token rotation on rate limits
    - Configurable retry logic with exponential backoff
    - VKScript execute() support
    - Comprehensive error handling
    """

    def __init__(self, token_manager: TokenManager):
        """
        Initialize VK client

        Args:
            token_manager: TokenManager instance for token rotation
        """
        self.token_manager = token_manager
        self.api_version = config.vk_api_version
        self.timeout = config.vk_request_timeout
        self.default_sleep = config.vk_default_sleep
        self.error_sleep = config.vk_error_sleep

        # Current API session
        self._current_token: Optional[str] = None
        self._api: Optional[vk.API] = None

        logger.info(f"VKClient initialized (API v{self.api_version})")

    def _get_api(self) -> vk.API:
        """
        Get or create VK API session with current token

        Returns:
            vk.API instance
        """
        token = self.token_manager.get_token()

        # Create new session if token changed
        if token != self._current_token:
            self._current_token = token
            self._api = CustomVKAPI(
                access_token=token,
                v=self.api_version,
                timeout=self.timeout
            )
            logger.debug("Created new VK API session")

        return self._api

    def call(
        self,
        method: str,
        params: Optional[Dict[str, Any]] = None,
        max_retries: int = 3
    ) -> Any:
        """
        Call VK API method with automatic retry and token rotation

        Args:
            method: VK API method name (e.g., 'users.get')
            params: Method parameters
            max_retries: Maximum number of retry attempts

        Returns:
            API response

        Raises:
            VkAPIError: If all retries failed
        """
        params = params or {}
        last_error = None

        actual_retries = max(max_retries, len(self.token_manager.tokens))
        for attempt in range(actual_retries):
            try:
                api = self._get_api()

                # Special handling for execute method
                if method == 'execute':
                    result = api.execute(**params)
                else:
                    # Call method dynamically
                    method_parts = method.split('.')
                    if len(method_parts) != 2:
                        raise ValueError(f"Invalid method format: {method}")

                    category = getattr(api, method_parts[0])
                    method_func = getattr(category, method_parts[1])
                    result = method_func(**params)

                # Report success to token manager
                self.token_manager.report_success(self._current_token)

                # Sleep to respect rate limits
                time.sleep(self.default_sleep + random.uniform(0, 0.1))

                return result

            except VkAPIError as e:
                last_error = e
                error_code = e.code
                error_msg = str(e)

                logger.warning(
                    f"VK API error on attempt {attempt + 1}/{max_retries}: "
                    f"[{error_code}] {error_msg}"
                )

                # Report error to token manager
                self.token_manager.report_error(
                    self._current_token,
                    error_code,
                    error_msg
                )

                # Check if we should retry
                if error_code in (9, 29):
                    unfrozen_tokens = [t for t in self.token_manager.tokens if not t.is_dead and not t.is_frozen]
                    if unfrozen_tokens:
                        logger.warning(
                            f"VK API error [{error_code}] hit on current token. "
                            f"Rotating to next available token ({len(unfrozen_tokens)} remaining)..."
                        )
                        continue
                    else:
                        logger.error(
                            f"VK API error [{error_code}] hit and no other available tokens in pool. "
                            f"Stopping scraper execution."
                        )
                        raise
                elif error_code in (5, 6):
                    # Rate limit errors - token will be frozen, get new one and retry
                    logger.info(f"Rate limit hit (error {error_code}), rotating to next token...")
                    time.sleep(self.error_sleep)
                    continue
                elif error_code == 14:
                    # Captcha - token frozen, propagate to parser
                    logger.warning("Captcha needed (error 14) — propagating to parser")
                    raise
                elif error_code == 10:  # Internal server error
                    logger.warning("VK internal error, retrying...")
                    time.sleep(self.error_sleep * 2)
                    continue
                else:
                    # Other errors - don't retry
                    raise

            except Exception as e:
                logger.error(f"Unexpected error: {e}")
                last_error = e
                time.sleep(self.error_sleep)

        # All retries failed
        raise last_error

    def execute(
        self,
        code: str,
        max_retries: int = 3
    ) -> Any:
        """
        Execute VKScript code with automatic retry

        Args:
            code: VKScript code to execute
            max_retries: Maximum number of retry attempts

        Returns:
            Execution result
        """
        return self.call('execute', {'code': code}, max_retries=max_retries)

    def groups_get_by_id(
        self,
        group_ids: str,
        fields: Optional[str] = None
    ) -> list:
        """
        Get information about groups

        Args:
            group_ids: Comma-separated group IDs
            fields: Additional fields to return

        Returns:
            List of group objects
        """
        params = {'group_ids': group_ids}
        if fields:
            params['fields'] = fields

        return self.call('groups.getById', params)

    def groups_get_members(
        self,
        group_id: int,
        count: int = 1000,
        offset: int = 0,
        fields: Optional[str] = None,
        sort: str = "id_asc"
    ) -> Dict:
        """
        Get group members

        Args:
            group_id: Group ID
            count: Number of members to return (max 1000)
            offset: Offset for pagination
            fields: Additional user fields
            sort: Sorting order of members

        Returns:
            Dictionary with 'count' and 'items' keys
        """
        params = {
            'group_id': group_id,
            'count': count,
            'offset': offset,
            'sort': sort
        }
        if fields:
            params['fields'] = fields

        return self.call('groups.getMembers', params)

    def wall_get(
        self,
        owner_id: int,
        count: int = 100,
        offset: int = 0,
        extended: int = 0
    ) -> Dict:
        """
        Get wall posts

        Args:
            owner_id: Wall owner ID (negative for groups)
            count: Number of posts to return (max 100)
            offset: Offset for pagination
            extended: Return extended info

        Returns:
            Dictionary with 'count' and 'items' keys
        """
        params = {
            'owner_id': owner_id,
            'count': count,
            'offset': offset,
            'extended': extended
        }

        return self.call('wall.get', params)

    def users_get(
        self,
        user_ids: str,
        fields: Optional[str] = None
    ) -> list:
        """
        Get user information

        Args:
            user_ids: Comma-separated user IDs
            fields: Additional fields to return

        Returns:
            List of user objects
        """
        params = {'user_ids': user_ids}
        if fields:
            params['fields'] = fields

        return self.call('users.get', params)

    def batch_execute(
        self,
        method: str,
        params_list: list,
        batch_size: int = 25
    ) -> list:
        """
        Execute multiple API calls in batches using execute()

        Args:
            method: VK API method name
            params_list: List of parameter dictionaries
            batch_size: Number of calls per execute (max 25)

        Returns:
            Combined results from all batches
        """
        results = []

        for i in range(0, len(params_list), batch_size):
            batch = params_list[i:i + batch_size]

            # Build VKScript code
            calls = []
            for params in batch:
                params_str = ', '.join(
                    f'"{k}": {self._format_param(v)}'
                    for k, v in params.items()
                )
                calls.append(f'API.{method}({{{params_str}}})')

            code = f'return [{", ".join(calls)}];'

            batch_results = self.execute(code)
            if batch_results:
                results.extend(batch_results)

        return results

    def _format_param(self, value: Any) -> str:
        """Format parameter value for VKScript"""
        if isinstance(value, str):
            return f'"{value}"'
        elif isinstance(value, bool):
            return 'true' if value else 'false'
        elif value is None:
            return 'null'
        else:
            return str(value)
