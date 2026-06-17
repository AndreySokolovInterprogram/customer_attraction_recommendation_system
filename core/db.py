"""
Database manager for PostgreSQL
Handles connections, schema creation, and data operations
"""
import psycopg2
from psycopg2.extras import execute_values
from typing import Optional, List, Tuple, Any
import logging
from contextlib import contextmanager

from .config import config


logger = logging.getLogger(__name__)


class Database:
    """
    PostgreSQL database manager with connection pooling and schema management

    Features:
    - Automatic schema creation
    - Context manager for transactions
    - Bulk insert with execute_values
    - Connection reuse
    """

    def __init__(self):
        """Initialize database connection"""
        self.host = config.db_host
        self.port = config.db_port
        self.user = config.db_user
        self.password = config.db_password
        self.database = config.db_name
        self.schema = config.db_schema

        self._connection: Optional[psycopg2.extensions.connection] = None

        logger.info(f"Database initialized: {self.host}:{self.port}/{self.database}")

    def get_connection(self) -> psycopg2.extensions.connection:
        """
        Get or create database connection

        Returns:
            Active PostgreSQL connection
        """
        if self._connection is None or self._connection.closed:
            try:
                self._connection = psycopg2.connect(
                    host=self.host,
                    port=self.port,
                    user=self.user,
                    password=self.password,
                    database=self.database,
                    options=f"-c search_path={self.schema}"
                )
                self._connection.autocommit = True
                logger.info(f"Connected to database (schema: {self.schema})")
            except Exception as e:
                logger.error(f"Failed to connect to database: {e}")
                raise

        return self._connection

    @contextmanager
    def transaction(self):
        """
        Context manager for database transactions

        Usage:
            with db.transaction() as cursor:
                cursor.execute("INSERT INTO ...")
        """
        conn = self.get_connection()
        old_autocommit = conn.autocommit
        conn.autocommit = False

        cursor = conn.cursor()
        try:
            yield cursor
            conn.commit()
        except Exception as e:
            conn.rollback()
            logger.error(f"Transaction failed: {e}")
            raise
        finally:
            cursor.close()
            conn.autocommit = old_autocommit

    def execute(self, query: str, params: Optional[tuple] = None) -> Optional[List[Tuple]]:
        """
        Execute SQL query

        Args:
            query: SQL query string
            params: Query parameters

        Returns:
            Query results (for SELECT) or None
        """
        conn = self.get_connection()
        with conn.cursor() as cursor:
            cursor.execute(query, params)
            if cursor.description:  # SELECT query
                return cursor.fetchall()
        return None

    def execute_many(self, query: str, data: List[Tuple]):
        """
        Execute query with multiple parameter sets

        Args:
            query: SQL query with placeholders
            data: List of parameter tuples
        """
        conn = self.get_connection()
        with conn.cursor() as cursor:
            execute_values(cursor, query, data)

    def bulk_upsert(
        self,
        table: str,
        columns: List[str],
        data: List[Tuple],
        conflict_columns: List[str],
        update_columns: Optional[List[str]] = None
    ):
        """
        Bulk insert with ON CONFLICT DO UPDATE

        Args:
            table: Table name
            columns: Column names
            data: List of data tuples
            conflict_columns: Columns for conflict detection
            update_columns: Columns to update on conflict (None = all except conflict)
        """
        if not data:
            return

        if update_columns is None:
            update_columns = [c for c in columns if c not in conflict_columns]

        columns_str = ", ".join(columns)
        conflict_str = ", ".join(conflict_columns)
        update_str = ", ".join(f"{col} = EXCLUDED.{col}" for col in update_columns)

        query = f"""
            INSERT INTO {table} ({columns_str})
            VALUES %s
            ON CONFLICT ({conflict_str}) DO UPDATE SET
                {update_str};
        """

        conn = self.get_connection()
        with conn.cursor() as cursor:
            execute_values(cursor, query, data)

        logger.debug(f"Bulk upserted {len(data)} rows into {table}")

    def create_schema(self):
        """Create database schema if not exists"""
        conn = self.get_connection()

        with conn.cursor() as cursor:
            # Create schema
            cursor.execute(f"CREATE SCHEMA IF NOT EXISTS {self.schema};")
            cursor.execute(f"SET search_path TO {self.schema};")

            logger.info(f"Schema '{self.schema}' ready")

            # Create tables
            self._create_groups_table(cursor)
            self._create_users_table(cursor)
            self._create_subscriptions_table(cursor)
            self._create_posts_table(cursor)
            self._create_comments_table(cursor)
            self._create_indexes(cursor)

            # Add column if not exists to support migrations/existing DBs
            try:
                cursor.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS members_scraped_at TIMESTAMP;")
            except Exception as e:
                logger.warning(f"Could not add members_scraped_at column: {e}")

            logger.info("All tables created successfully")

    def _create_indexes(self, cursor):
        """Create indexes for better performance"""
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_users_closed ON users(is_closed);
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_users_deactivated ON users(deactivated);
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_posts_date ON posts(date);
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_posts_owner ON posts(owner_id);
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_subscriptions_user ON subscriptions(user_id);
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_subscriptions_group ON subscriptions(group_id);
        """)
        logger.debug("Indexes created")

    def _create_groups_table(self, cursor):
        """Create groups table"""
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS groups (
                id BIGINT PRIMARY KEY,
                name TEXT,
                screen_name TEXT,
                type TEXT,
                is_closed SMALLINT,
                deactivated TEXT,
                members_count INT,
                description TEXT,
                status TEXT,
                site TEXT,
                verified BOOLEAN,
                age_limits SMALLINT,
                city_id INT,
                country_id INT,
                start_date DATE,
                market_enabled BOOLEAN,
                counters_photos INT,
                counters_videos INT,
                counters_topics INT,
                counters_docs INT,
                cover_url TEXT,
                photo_max_url TEXT,
                scraped_at TIMESTAMP,
                members_scraped_at TIMESTAMP
            );
        """)
        logger.debug("Table 'groups' ready")

    def _create_users_table(self, cursor):
        """Create users table"""
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id BIGINT PRIMARY KEY,
                first_name TEXT,
                last_name TEXT,
                maiden_name TEXT,
                domain TEXT,
                sex SMALLINT,
                bdate TEXT,
                city_id INT,
                country_id INT,
                home_town TEXT,
                relation SMALLINT,
                relation_partner_id BIGINT,
                about TEXT,
                activities TEXT,
                interests TEXT,
                music TEXT,
                movies TEXT,
                tv TEXT,
                books TEXT,
                games TEXT,
                quotes TEXT,
                personal_political SMALLINT,
                personal_alcohol SMALLINT,
                personal_smoking SMALLINT,
                personal_religion TEXT,
                personal_people_main SMALLINT,
                personal_life_main SMALLINT,
                occupation_type TEXT,
                occupation_name TEXT,
                site TEXT,
                status TEXT,
                verified BOOLEAN,
                followers_count INT,
                friends_count INT,
                pages_count INT,
                last_seen TIMESTAMP,
                platform INT,
                photo_max_url TEXT,
                is_closed BOOLEAN,
                deactivated TEXT,
                career_json JSONB,
                universities_json JSONB,
                schools_json JSONB,
                relatives_json JSONB,
                scraped_at TIMESTAMP
            );
        """)
        logger.debug("Table 'users' ready")

    def _create_subscriptions_table(self, cursor):
        """Create subscriptions table"""
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS subscriptions (
                user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
                group_id BIGINT REFERENCES groups(id) ON DELETE CASCADE,
                scraped_at TIMESTAMP,
                PRIMARY KEY (user_id, group_id)
            );
        """)
        logger.debug("Table 'subscriptions' ready")

    def _create_posts_table(self, cursor):
        """Create posts table"""
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS posts (
                id BIGINT,
                owner_id BIGINT,
                owner_type TEXT,
                from_id BIGINT,
                text TEXT,
                date TIMESTAMP,
                post_type TEXT,
                is_pinned BOOLEAN,
                marked_as_ads BOOLEAN,
                likes_count INT,
                views_count INT,
                reposts_count INT,
                comments_count INT,
                is_copy BOOLEAN,
                copy_owner_id BIGINT,
                copy_post_id BIGINT,
                copy_text TEXT,
                has_photo BOOLEAN,
                has_video BOOLEAN,
                has_audio BOOLEAN,
                has_link BOOLEAN,
                photo_urls TEXT,
                video_urls TEXT,
                attachments JSONB,
                scraped_at TIMESTAMP,
                PRIMARY KEY (owner_id, id)
            );
        """)
        logger.debug("Table 'posts' ready")

    def _create_comments_table(self, cursor):
        """Create comments table"""
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS comments (
                id BIGINT PRIMARY KEY,
                owner_id BIGINT,
                post_id BIGINT,
                from_id BIGINT,
                text TEXT,
                date TIMESTAMP,
                reply_to_user BIGINT,
                reply_to_comment BIGINT,
                likes_count INT,
                scraped_at TIMESTAMP
            );
        """)
        logger.debug("Table 'comments' ready")

    def drop_test_schema(self):
        """Drop test schema (USE WITH CAUTION!)"""
        if self.schema == 'clustering_article':
            raise ValueError("Cannot drop production schema! Switch to test schema first.")

        conn = self.get_connection()
        with conn.cursor() as cursor:
            cursor.execute(f"DROP SCHEMA IF EXISTS {self.schema} CASCADE;")
            logger.warning(f"Test schema '{self.schema}' dropped")

        print(f"✅ Test schema '{self.schema}' has been dropped")

    def truncate_all_tables(self):
        """Truncate all tables in current schema (USE WITH CAUTION!)"""
        if self.schema == 'clustering_article':
            raise ValueError("Cannot truncate production schema! Switch to test schema first.")

        conn = self.get_connection()
        with conn.cursor() as cursor:
            cursor.execute(f"TRUNCATE TABLE comments, posts, subscriptions, users, groups CASCADE;")
            logger.warning(f"All tables in schema '{self.schema}' truncated")

        print(f"✅ All tables in '{self.schema}' have been truncated")

    def close(self):
        """Close database connection"""
        if self._connection and not self._connection.closed:
            self._connection.close()
            logger.info("Database connection closed")

    def __enter__(self):
        """Context manager entry"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.close()


# Global database instance
db = Database()
