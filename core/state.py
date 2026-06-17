"""
State manager for parser checkpoints
Replaces multiple JSON files with unified state storage
"""
import json
import os
from typing import Any, Dict, Optional
from pathlib import Path
import logging
from threading import Lock


logger = logging.getLogger(__name__)


class StateManager:
    """
    Unified state manager for all parsers

    Features:
    - Single JSON file for all parser states
    - Thread-safe operations
    - Automatic backup on save
    - Type-safe getters/setters
    """

    def __init__(self, state_file: str = "data/parser_state.json"):
        """
        Initialize state manager

        Args:
            state_file: Path to state file
        """
        self.state_file = Path(state_file)
        self.lock = Lock()
        self._state: Dict[str, Any] = {}

        # Load existing state
        self.load()

        logger.info(f"StateManager initialized (file: {self.state_file})")

    def load(self):
        """Load state from file"""
        with self.lock:
            if self.state_file.exists():
                try:
                    with open(self.state_file, 'r', encoding='utf-8') as f:
                        self._state = json.load(f)
                    logger.debug(f"Loaded state with {len(self._state)} keys")
                except Exception as e:
                    logger.error(f"Failed to load state: {e}")
                    self._state = {}
            else:
                self._state = {}
                logger.debug("No existing state file, starting fresh")

    def save(self):
        """Save state to file with backup"""
        with self.lock:
            try:
                # Create backup if file exists
                if self.state_file.exists():
                    backup_file = self.state_file.with_suffix('.json.bak')
                    # Use replace() instead of rename() to handle existing backup on Windows
                    self.state_file.replace(backup_file)

                # Save new state
                with open(self.state_file, 'w', encoding='utf-8') as f:
                    json.dump(self._state, f, indent=2, ensure_ascii=False)

                logger.debug(f"State saved ({len(self._state)} keys)")

            except Exception as e:
                logger.error(f"Failed to save state: {e}")
                raise

    def get(self, key: str, default: Any = None) -> Any:
        """
        Get value from state

        Args:
            key: State key (e.g., 'groups_parser.last_group_id')
            default: Default value if key not found

        Returns:
            State value or default
        """
        with self.lock:
            return self._state.get(key, default)

    def set(self, key: str, value: Any, save: bool = True):
        """
        Set value in state

        Args:
            key: State key
            value: Value to store
            save: Whether to save immediately
        """
        with self.lock:
            self._state[key] = value

        if save:
            self.save()

    def update(self, updates: Dict[str, Any], save: bool = True):
        """
        Update multiple values at once

        Args:
            updates: Dictionary of key-value pairs
            save: Whether to save immediately
        """
        with self.lock:
            self._state.update(updates)

        if save:
            self.save()

    def delete(self, key: str, save: bool = True):
        """
        Delete key from state

        Args:
            key: State key to delete
            save: Whether to save immediately
        """
        with self.lock:
            if key in self._state:
                del self._state[key]

        if save:
            self.save()

    def clear(self, save: bool = True):
        """
        Clear all state

        Args:
            save: Whether to save immediately
        """
        with self.lock:
            self._state = {}

        if save:
            self.save()

    def get_parser_state(self, parser_name: str) -> Dict[str, Any]:
        """
        Get all state for a specific parser

        Args:
            parser_name: Parser identifier (e.g., 'groups', 'posts')

        Returns:
            Dictionary with parser state
        """
        prefix = f"{parser_name}."
        with self.lock:
            return {
                key[len(prefix):]: value
                for key, value in self._state.items()
                if key.startswith(prefix)
            }

    def set_parser_state(self, parser_name: str, state: Dict[str, Any], save: bool = True):
        """
        Set all state for a specific parser

        Args:
            parser_name: Parser identifier
            state: Dictionary with parser state
            save: Whether to save immediately
        """
        prefix = f"{parser_name}."
        updates = {f"{prefix}{key}": value for key, value in state.items()}
        self.update(updates, save=save)

    def clear_parser_state(self, parser_name: str, save: bool = True):
        """
        Clear all state for a specific parser

        Args:
            parser_name: Parser identifier
            save: Whether to save immediately
        """
        prefix = f"{parser_name}."
        with self.lock:
            keys_to_delete = [key for key in self._state if key.startswith(prefix)]
            for key in keys_to_delete:
                del self._state[key]

        if save:
            self.save()

    def get_all(self) -> Dict[str, Any]:
        """Get all state (copy)"""
        with self.lock:
            return self._state.copy()

    def __repr__(self) -> str:
        return f"StateManager(file={self.state_file}, keys={len(self._state)})"


# Convenience classes for specific parsers
class GroupsParserState:
    """State manager for groups parser"""

    def __init__(self, state_manager: StateManager):
        self.state = state_manager
        self.prefix = "groups"

    @property
    def last_group_id(self) -> Optional[int]:
        return self.state.get(f"{self.prefix}.last_group_id")

    @last_group_id.setter
    def last_group_id(self, value: Optional[int]):
        self.state.set(f"{self.prefix}.last_group_id", value)

    @property
    def offset(self) -> int:
        return self.state.get(f"{self.prefix}.offset", 0)

    @offset.setter
    def offset(self, value: int):
        self.state.set(f"{self.prefix}.offset", value)

    def reset(self):
        self.state.clear_parser_state(self.prefix)


class MembersParserState:
    """State manager for members parser"""

    def __init__(self, state_manager: StateManager):
        self.state = state_manager
        self.prefix = "members"

    @property
    def last_group_id(self) -> Optional[int]:
        return self.state.get(f"{self.prefix}.last_group_id")

    @last_group_id.setter
    def last_group_id(self, value: Optional[int]):
        self.state.set(f"{self.prefix}.last_group_id", value)

    @property
    def offset(self) -> int:
        return self.state.get(f"{self.prefix}.offset", 0)

    @offset.setter
    def offset(self, value: int):
        self.state.set(f"{self.prefix}.offset", value)

    def reset(self):
        self.state.clear_parser_state(self.prefix)


class PostsParserState:
    """State manager for posts parser"""

    def __init__(self, state_manager: StateManager):
        self.state = state_manager
        self.prefix = "posts"

    @property
    def last_group_id(self) -> Optional[int]:
        return self.state.get(f"{self.prefix}.last_group_id")

    @last_group_id.setter
    def last_group_id(self, value: Optional[int]):
        self.state.set(f"{self.prefix}.last_group_id", value)

    @property
    def offset(self) -> int:
        return self.state.get(f"{self.prefix}.offset", 0)

    @offset.setter
    def offset(self, value: int):
        self.state.set(f"{self.prefix}.offset", value)

    def reset(self):
        self.state.clear_parser_state(self.prefix)


class UserPostsParserState:
    """State manager for user posts parser"""

    def __init__(self, state_manager: StateManager):
        self.state = state_manager
        self.prefix = "user_posts"

    @property
    def last_user_id(self) -> int:
        return self.state.get(f"{self.prefix}.last_user_id", 0)

    @last_user_id.setter
    def last_user_id(self, value: int):
        self.state.set(f"{self.prefix}.last_user_id", value)

    def reset(self):
        self.state.clear_parser_state(self.prefix)


class UsersProfileParserState:
    """State manager for users profile enrichment parser"""

    def __init__(self, state_manager: StateManager):
        self.state = state_manager
        self.prefix = "users_profile"

    @property
    def last_user_id(self) -> int:
        return self.state.get(f"{self.prefix}.last_user_id", 0)

    @last_user_id.setter
    def last_user_id(self, value: int):
        self.state.set(f"{self.prefix}.last_user_id", value)

    def reset(self):
        self.state.clear_parser_state(self.prefix)


# Global state manager instance
state_manager = StateManager()
