"""
Analytics and filtering processors
Combines logic from chose_best_users.py and check_collect_members.py
"""
import asyncio
import aiohttp
from typing import List, Optional, Tuple
import logging

from core.db import db
from core.config import config


logger = logging.getLogger(__name__)


class UserProfileFilter:
    """
    Filter users by profile completeness

    Based on chose_best_users.py
    Creates filtered table with high-quality user profiles
    """

    def __init__(self, database=None):
        """
        Initialize user profile filter

        Args:
            database: Database instance (uses global if None)
        """
        self.db = database if database is not None else db

    def filter_full_profiles(
        self,
        target_table: str = "new_users",
        hours_threshold: int = 50
    ) -> int:
        """
        Filter users with complete profiles into new table

        Args:
            target_table: Name of target table
            hours_threshold: Maximum age of data in hours

        Returns:
            Number of users copied
        """
        print(f"🛠 Creating table {target_table} (if not exists)...")

        # Create target table
        create_query = f"""
            CREATE TABLE IF NOT EXISTS {target_table} (
                LIKE users INCLUDING ALL
            );
        """
        self.db.execute(create_query)

        # Build filter conditions
        filter_sql = f"""
            WHERE
                -- Required technical fields
                first_name IS NOT NULL AND first_name != ''
                AND last_name IS NOT NULL AND last_name != ''
                AND domain IS NOT NULL AND domain != ''
                AND sex IS NOT NULL
                AND photo_max_url IS NOT NULL
                AND followers_count IS NOT NULL
                AND platform IS NOT NULL
                AND last_seen IS NOT NULL

                -- Geo and personal data
                AND city_id IS NOT NULL
                AND country_id IS NOT NULL
                AND bdate IS NOT NULL
                AND status IS NOT NULL AND status != ''

                -- Optional but valuable
                AND site IS NOT NULL AND site != ''

                -- Fresh data only
                AND scraped_at > NOW() - INTERVAL '{hours_threshold} hours'
        """

        # Count matching users
        print("📊 Analyzing matching users...")
        count_query = f"SELECT COUNT(*) FROM users {filter_sql}"
        result = self.db.execute(count_query)
        count = result[0][0] if result else 0

        print(f"   🔎 Found users: {count:,}")

        if count == 0:
            print("   ⚠️ No users match criteria. Try relaxing 'site' or 'status' requirements.")
            return 0

        # Copy users
        print(f"🚀 Copying {count:,} users to {target_table}...")
        insert_query = f"""
            INSERT INTO {target_table}
            SELECT * FROM users
            {filter_sql}
            ON CONFLICT (id) DO NOTHING;
        """

        with self.db.transaction() as cursor:
            cursor.execute(insert_query)
            inserted = cursor.rowcount

        print(f"✅ Successfully copied: {inserted:,}")
        return inserted


class GroupAccessChecker:
    """
    Check which groups have restricted member access

    Based on check_collect_members.py
    Uses async requests to quickly check all groups
    """

    def __init__(self, vk_token: Optional[str] = None):
        """
        Initialize group access checker

        Args:
            vk_token: VK API token (uses first from config if None)
        """
        self.token = vk_token or config.vk_tokens[0]
        self.concurrent_requests = 4
        self.api_version = config.vk_api_version

    async def get_all_group_ids(self) -> List[int]:
        """
        Get all group IDs from database

        Returns:
            List of group IDs
        """
        query = "SELECT id FROM groups ORDER BY id"
        results = db.execute(query)
        return [row[0] for row in results] if results else []

    async def check_group_access(
        self,
        session: aiohttp.ClientSession,
        group_id: int,
        semaphore: asyncio.Semaphore
    ) -> Optional[int]:
        """
        Check if group members are accessible

        Args:
            session: aiohttp session
            group_id: Group ID to check
            semaphore: Concurrency limiter

        Returns:
            group_id if access is denied, None if accessible
        """
        url = "https://api.vk.com/method/groups.getMembers"
        params = {
            "group_id": group_id,
            "count": 0,
            "access_token": self.token,
            "v": self.api_version
        }

        async with semaphore:
            try:
                async with session.get(url, params=params) as resp:
                    data = await resp.json()

                    # Rate limiting
                    await asyncio.sleep(0.35)

                    if 'error' in data:
                        error_code = data['error']['error_code']
                        error_msg = data['error']['error_msg']

                        # Access denied errors
                        if error_code in [15, 30, 203]:
                            print(f"🔒 Group {group_id}: Access denied ({error_msg})")
                            return group_id
                        elif error_code == 6:
                            print(f"⚠️ Group {group_id}: Rate limit!")
                            return None
                        else:
                            print(f"❓ Group {group_id}: Error {error_code} - {error_msg}")
                            return group_id

                    # Success
                    print(f"✅ Group {group_id}: Access open")
                    return None

            except Exception as e:
                print(f"❌ Network error {group_id}: {e}")
                return None

    async def check_all_groups(self) -> List[int]:
        """
        Check access to all groups in database

        Returns:
            List of group IDs with restricted access
        """
        print("🔌 Fetching groups from database...")
        all_groups = await self.get_all_group_ids()
        print(f"📋 Total groups to check: {len(all_groups)}")

        if not all_groups:
            return []

        closed_groups = []
        semaphore = asyncio.Semaphore(self.concurrent_requests)

        async with aiohttp.ClientSession() as session:
            tasks = [
                self.check_group_access(session, gid, semaphore)
                for gid in all_groups
            ]

            results = await asyncio.gather(*tasks)
            closed_groups = [gid for gid in results if gid is not None]

        print("\n" + "=" * 50)
        print(f"🚫 GROUPS WITH RESTRICTED ACCESS ({len(closed_groups)}):")
        print("=" * 50)
        print(closed_groups)
        print("=" * 50)

        return closed_groups

    def run(self) -> List[int]:
        """
        Run group access checker (sync wrapper)

        Returns:
            List of restricted group IDs
        """
        import sys
        if sys.platform == 'win32':
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

        return asyncio.run(self.check_all_groups())


class UserStatistics:
    """
    Generate statistics about collected users
    """

    def __init__(self, database=None):
        """Initialize user statistics"""
        self.db = database if database is not None else db

    def get_stats(self) -> dict:
        """
        Get comprehensive user statistics

        Returns:
            Dictionary with statistics
        """
        stats = {}

        # Total users
        result = self.db.execute("SELECT COUNT(*) FROM users")
        stats['total_users'] = result[0][0] if result else 0

        # Users with full profiles
        result = self.db.execute("""
            SELECT COUNT(*) FROM users
            WHERE photo_max_url IS NOT NULL
        """)
        stats['enriched_users'] = result[0][0] if result else 0

        # Open profiles
        result = self.db.execute("""
            SELECT COUNT(*) FROM users
            WHERE is_closed = FALSE AND deactivated IS NULL
        """)
        stats['open_profiles'] = result[0][0] if result else 0

        # Gender distribution
        result = self.db.execute("""
            SELECT sex, COUNT(*) FROM users
            WHERE sex IS NOT NULL
            GROUP BY sex
        """)
        stats['gender'] = {row[0]: row[1] for row in result} if result else {}

        # Users with posts
        result = self.db.execute("""
            SELECT COUNT(DISTINCT owner_id) FROM posts
            WHERE owner_type = 'user'
        """)
        stats['users_with_posts'] = result[0][0] if result else 0

        return stats

    def print_stats(self):
        """Print formatted statistics"""
        stats = self.get_stats()

        print("\n" + "=" * 50)
        print("📊 USER STATISTICS")
        print("=" * 50)
        print(f"Total users:          {stats['total_users']:,}")
        print(f"Enriched profiles:    {stats['enriched_users']:,}")
        print(f"Open profiles:        {stats['open_profiles']:,}")
        print(f"Users with posts:     {stats['users_with_posts']:,}")
        print("\nGender distribution:")
        for sex, count in stats['gender'].items():
            sex_label = {0: 'Unknown', 1: 'Female', 2: 'Male'}.get(sex, 'Other')
            print(f"  {sex_label}: {count:,}")
        print("=" * 50)
