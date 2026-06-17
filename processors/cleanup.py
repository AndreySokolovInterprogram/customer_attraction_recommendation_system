"""
Cleanup processors
Combines logic from delete_groups.py and delete_old_post.py
"""
from typing import List, Optional
from datetime import datetime, timedelta
import logging

from core.db import db


logger = logging.getLogger(__name__)


class GroupsCleaner:
    """
    Delete groups from database

    Based on delete_groups.py
    """

    def __init__(self, database=None):
        """
        Initialize groups cleaner

        Args:
            database: Database instance (uses global if None)
        """
        self.db = database if database is not None else db

    def delete_groups(self, group_ids: List[int]) -> int:
        """
        Delete groups by IDs

        Args:
            group_ids: List of group IDs to delete

        Returns:
            Number of groups deleted
        """
        if not group_ids:
            print("⚠️ No group IDs provided")
            return 0

        print(f"🗑 Deleting {len(group_ids)} groups...")

        query = "DELETE FROM groups WHERE id IN %s"

        with self.db.transaction() as cursor:
            cursor.execute(query, (tuple(group_ids),))
            deleted_count = cursor.rowcount

        print(f"✅ Deleted {deleted_count} groups from database")

        if deleted_count < len(group_ids):
            print(f"ℹ️ (Requested {len(group_ids)}, but some IDs were not in database)")

        return deleted_count

    def delete_deactivated_groups(self) -> int:
        """
        Delete all deactivated (banned/deleted) groups

        Returns:
            Number of groups deleted
        """
        print("🗑 Deleting deactivated groups...")

        query = "DELETE FROM groups WHERE deactivated IS NOT NULL"

        with self.db.transaction() as cursor:
            cursor.execute(query)
            deleted_count = cursor.rowcount

        print(f"✅ Deleted {deleted_count} deactivated groups")
        return deleted_count

    def delete_empty_groups(self, min_members: int = 100) -> int:
        """
        Delete groups with too few members

        Args:
            min_members: Minimum member count threshold

        Returns:
            Number of groups deleted
        """
        print(f"🗑 Deleting groups with less than {min_members} members...")

        query = f"DELETE FROM groups WHERE members_count < {min_members}"

        with self.db.transaction() as cursor:
            cursor.execute(query)
            deleted_count = cursor.rowcount

        print(f"✅ Deleted {deleted_count} small groups")
        return deleted_count


class PostsCleaner:
    """
    Delete old posts from database

    Based on delete_old_post.py
    """

    def __init__(self, database=None):
        """
        Initialize posts cleaner

        Args:
            database: Database instance (uses global if None)
        """
        self.db = database if database is not None else db

    def delete_old_posts(self, months: int = 6, cleanup_comments: bool = True) -> dict:
        """
        Delete posts older than specified months

        Args:
            months: Age threshold in months
            cleanup_comments: Whether to delete orphaned comments

        Returns:
            Dictionary with deletion counts
        """
        print(f"🧹 Deleting posts older than {months} months...")

        query = """
            DELETE FROM posts
            WHERE date < NOW() - INTERVAL '%s month'
        """

        with self.db.transaction() as cursor:
            cursor.execute(query % int(months))
            deleted_posts = cursor.rowcount

        print(f"✅ Deleted {deleted_posts:,} old posts")

        deleted_comments = 0
        if cleanup_comments and deleted_posts > 0:
            print("🧹 Deleting orphaned comments...")

            query = """
                DELETE FROM comments
                WHERE (owner_id, post_id) NOT IN (
                    SELECT owner_id, id FROM posts
                )
            """

            with self.db.transaction() as cursor:
                cursor.execute(query)
                deleted_comments = cursor.rowcount

            print(f"✅ Deleted {deleted_comments:,} orphaned comments")

        return {
            'posts': deleted_posts,
            'comments': deleted_comments
        }

    def delete_posts_by_date_range(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None
    ) -> int:
        """
        Delete posts within specific date range

        Args:
            start_date: Start date (inclusive)
            end_date: End date (inclusive)

        Returns:
            Number of posts deleted
        """
        conditions = []
        params = []

        if start_date:
            conditions.append("date >= %s")
            params.append(start_date)

        if end_date:
            conditions.append("date <= %s")
            params.append(end_date)

        if not conditions:
            print("⚠️ No date range specified")
            return 0

        where_clause = " AND ".join(conditions)
        query = f"DELETE FROM posts WHERE {where_clause}"

        print(f"🗑 Deleting posts in date range...")

        with self.db.transaction() as cursor:
            cursor.execute(query, tuple(params))
            deleted_count = cursor.rowcount

        print(f"✅ Deleted {deleted_count:,} posts")
        return deleted_count

    def delete_posts_by_owner(self, owner_ids: List[int], owner_type: str = 'group') -> int:
        """
        Delete all posts from specific owners

        Args:
            owner_ids: List of owner IDs
            owner_type: 'group' or 'user'

        Returns:
            Number of posts deleted
        """
        if not owner_ids:
            print("⚠️ No owner IDs provided")
            return 0

        print(f"🗑 Deleting posts from {len(owner_ids)} {owner_type}s...")

        query = """
            DELETE FROM posts
            WHERE owner_id IN %s AND owner_type = %s
        """

        with self.db.transaction() as cursor:
            cursor.execute(query, (tuple(owner_ids), owner_type))
            deleted_count = cursor.rowcount

        print(f"✅ Deleted {deleted_count:,} posts")
        return deleted_count


class DatabaseCleaner:
    """
    Comprehensive database cleanup utilities
    """

    def __init__(self, database=None):
        """Initialize database cleaner"""
        self.db = database if database is not None else db
        self.groups_cleaner = GroupsCleaner(database)
        self.posts_cleaner = PostsCleaner(database)

    def vacuum_analyze(self):
        """
        Run VACUUM ANALYZE to reclaim space and update statistics
        """
        print("🧹 Running VACUUM ANALYZE...")

        # Note: VACUUM cannot run inside transaction
        conn = self.db.get_connection()
        old_autocommit = conn.autocommit
        conn.autocommit = True

        try:
            with conn.cursor() as cursor:
                cursor.execute("VACUUM ANALYZE")
            print("✅ VACUUM ANALYZE completed")
        finally:
            conn.autocommit = old_autocommit

    def get_table_sizes(self) -> dict:
        """
        Get size of all tables

        Returns:
            Dictionary with table sizes
        """
        query = """
            SELECT
                tablename,
                pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS size
            FROM pg_tables
            WHERE schemaname = %s
            ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC
        """

        results = self.db.execute(query, (self.db.schema,))

        if not results:
            return {}

        return {row[0]: row[1] for row in results}

    def print_table_sizes(self):
        """Print formatted table sizes"""
        sizes = self.get_table_sizes()

        print("\n" + "=" * 50)
        print("💾 TABLE SIZES")
        print("=" * 50)
        for table, size in sizes.items():
            print(f"{table:20s} {size}")
        print("=" * 50)
