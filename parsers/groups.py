"""
Groups parser - collects information about VK groups
Combines logic from collect_groups.py and get_groups_info.py
"""
import time
from typing import List, Tuple, Optional, Dict, Any
from datetime import datetime

from parsers.base import BaseParser
from core.config import config
from core.state import GroupsParserState


class GroupsParser(BaseParser):
    """
    Parser for collecting VK groups information

    Features:
    - Collects detailed group metadata
    - Processes groups in batches (500 per request)
    - Extracts counters, cover images, verification status
    - Can work with predefined list or database query
    """

    def __init__(self, group_ids: Optional[List[int]] = None, test_limit: Optional[int] = None):
        """
        Initialize groups parser

        Args:
            group_ids: List of group IDs to process (None = get from DB)
            test_limit: Limit number of groups to process (for testing)
        """
        super().__init__(test_limit=test_limit)
        self.parser_name = "groups"

        self.group_ids = group_ids
        self.batch_size = 100  # Reduced from 500 to avoid timeouts
        self.vk_sleep = config.vk_default_sleep

        self.state = GroupsParserState(self.state_manager)

        self.log("Groups parser initialized")

    def get_groups_from_db(self) -> List[int]:
        """
        Get list of group IDs from database

        Returns:
            List of group IDs
        """
        query = "SELECT id FROM groups ORDER BY id ASC"
        results = self.db.execute(query)
        return [row[0] for row in results] if results else []

    def parse_vk_date(self, date_str: Any) -> Optional[str]:
        """
        Parse VK date format to PostgreSQL DATE format

        Args:
            date_str: VK date (YYYYMMDD string or timestamp)

        Returns:
            Date string in YYYY-MM-DD format or None
        """
        if not date_str:
            return None

        # If timestamp
        if isinstance(date_str, int):
            return datetime.fromtimestamp(date_str).strftime('%Y-%m-%d')

        # If string YYYYMMDD
        if len(str(date_str)) == 8:
            try:
                d = str(date_str)
                return f"{d[0:4]}-{d[4:6]}-{d[6:8]}"
            except:
                return None

        return None

    def get_max_cover_url(self, cover_obj: Optional[Dict]) -> Optional[str]:
        """
        Extract URL of largest cover image

        Args:
            cover_obj: VK cover object

        Returns:
            URL of largest image or None
        """
        if not cover_obj or not cover_obj.get('enabled'):
            return None

        images = cover_obj.get('images', [])
        if not images:
            return None

        try:
            sorted_imgs = sorted(images, key=lambda x: x.get('width', 0))
            return sorted_imgs[-1].get('url')
        except:
            return None

    def prepare_group_data(self, group: Dict) -> Tuple:
        """
        Parse group object into database tuple

        Args:
            group: VK group object

        Returns:
            Tuple ready for database insertion
        """
        counters = group.get('counters', {})
        cover_url = self.get_max_cover_url(group.get('cover'))
        start_date = self.parse_vk_date(group.get('start_date'))

        return (
            group['id'],
            group.get('name', '')[:255],
            group.get('screen_name'),
            group.get('type'),
            group.get('is_closed'),
            group.get('deactivated'),
            group.get('members_count', 0),
            group.get('description', ''),
            group.get('status', ''),
            group.get('site', ''),
            bool(group.get('verified', 0)),
            group.get('age_limits', 1),
            group.get('city', {}).get('id'),
            group.get('country', {}).get('id'),
            start_date,
            bool(group.get('market', {}).get('enabled', 0)),
            counters.get('photos', 0),
            counters.get('videos', 0),
            counters.get('topics', 0),
            counters.get('docs', 0),
            cover_url,
            group.get('photo_200') or group.get('photo_max'),
            datetime.now()
        )

    def fetch_groups_info(self, group_ids: List[int]) -> List[Tuple]:
        """
        Fetch detailed information about groups from VK API

        Args:
            group_ids: List of group IDs

        Returns:
            List of tuples ready for database insertion
        """
        all_groups_data = []

        # Fields to request
        fields = (
            "members_count,"
            "description,"
            "status,"
            "site,"
            "verified,"
            "age_limits,"
            "city,"
            "country,"
            "start_date,"
            "market,"
            "counters,"
            "cover"
        )

        # Process in batches of 500
        for i in range(0, len(group_ids), self.batch_size):
            batch = group_ids[i:i + self.batch_size]

            self.log(f"Requesting info for {len(batch)} groups...")

            try:
                response = self.vk.groups_get_by_id(
                    group_ids=",".join(map(str, batch)),
                    fields=fields
                )

                # Parse each group
                for group in response:
                    group_data = self.prepare_group_data(group)
                    all_groups_data.append(group_data)

                time.sleep(self.vk_sleep)

            except Exception as e:
                self.log(f"Error fetching batch: {e}", "error")
                time.sleep(config.vk_error_sleep)

        return all_groups_data

    def save_groups(self, groups_data: List[Tuple]):
        """
        Save groups to database

        Args:
            groups_data: List of group tuples
        """
        if not groups_data:
            return

        try:
            self.db.bulk_upsert(
                table='groups',
                columns=[
                    'id', 'name', 'screen_name', 'type', 'is_closed', 'deactivated',
                    'members_count', 'description', 'status', 'site', 'verified',
                    'age_limits', 'city_id', 'country_id', 'start_date', 'market_enabled',
                    'counters_photos', 'counters_videos', 'counters_topics', 'counters_docs',
                    'cover_url', 'photo_max_url', 'scraped_at'
                ],
                data=groups_data,
                conflict_columns=['id'],
                update_columns=[
                    'name', 'screen_name', 'type', 'is_closed', 'deactivated',
                    'members_count', 'description', 'status', 'site', 'verified',
                    'age_limits', 'city_id', 'country_id', 'start_date', 'market_enabled',
                    'counters_photos', 'counters_videos', 'counters_topics', 'counters_docs',
                    'cover_url', 'photo_max_url', 'scraped_at'
                ]
            )

            self.log(f"Saved/updated {len(groups_data)} groups")

        except Exception as e:
            self.log(f"Database error: {e}", "error")

    def run(self):
        """Run groups parser"""
        # Determine which groups to process
        if self.group_ids is None:
            self.log("No group IDs provided, fetching from database...")
            target_ids = self.get_groups_from_db()

            if not target_ids:
                self.log("No groups found in database. Please provide group IDs.", "warning")
                return
        else:
            target_ids = self.group_ids

        # Apply test limit
        if self.test_mode and len(target_ids) > self.test_limit:
            self.log(f"🧪 TEST MODE: Limiting to {self.test_limit} groups (from {len(target_ids)})", "warning")
            target_ids = target_ids[:self.test_limit]

        self.log(f"Processing {len(target_ids)} groups")

        # Fetch and save
        groups_data = self.fetch_groups_info(target_ids)

        if groups_data:
            self.save_groups(groups_data)
            self.log(f"Successfully processed {len(groups_data)} groups")
        else:
            self.log("No data retrieved", "warning")


class GroupsInitializer:
    """
    Helper class to initialize groups table with predefined IDs

    This is useful for first-time setup when you have a list of group IDs
    but no data in the database yet.
    """

    def __init__(self, db):
        """
        Initialize groups initializer

        Args:
            db: Database instance
        """
        self.db = db

    def insert_group_ids(self, group_ids: List[int]):
        """
        Insert group IDs into database with minimal data

        Args:
            group_ids: List of group IDs
        """
        unique_group_ids = list(dict.fromkeys(group_ids))
        duplicates_count = len(group_ids) - len(unique_group_ids)
        if duplicates_count > 0:
            print(f"⚠️ Ignored {duplicates_count} duplicate group IDs from input.")

        data = [
            (gid, None, None, None, None, None, 0, None, None, None, None,
             None, None, None, None, None, 0, 0, 0, 0, None, None, datetime.now())
            for gid in unique_group_ids
        ]

        try:
            self.db.bulk_upsert(
                table='groups',
                columns=[
                    'id', 'name', 'screen_name', 'type', 'is_closed', 'deactivated',
                    'members_count', 'description', 'status', 'site', 'verified',
                    'age_limits', 'city_id', 'country_id', 'start_date', 'market_enabled',
                    'counters_photos', 'counters_videos', 'counters_topics', 'counters_docs',
                    'cover_url', 'photo_max_url', 'scraped_at'
                ],
                data=data,
                conflict_columns=['id']
            )

            print(f"Inserted {len(unique_group_ids)} group IDs")

        except Exception as e:
            print(f"Error inserting group IDs: {e}")
