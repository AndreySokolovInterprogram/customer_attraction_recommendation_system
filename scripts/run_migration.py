#!/usr/bin/env python3
"""
Run database migration to add media processing columns
"""
import sys
from pathlib import Path

# Add parent directory to path to import core modules
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.db import db
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def run_migration():
    """Execute migration SQL file"""
    migration_file = Path(__file__).parent.parent / 'migrations' / 'add_media_processing_columns.sql'

    if not migration_file.exists():
        logger.error(f"Migration file not found: {migration_file}")
        sys.exit(1)

    logger.info(f"Reading migration from: {migration_file}")
    with open(migration_file, 'r', encoding='utf-8') as f:
        migration_sql = f.read()

    try:
        logger.info(f"Executing migration on schema: {db.schema}")
        conn = db.get_connection()

        with conn.cursor() as cursor:
            cursor.execute(migration_sql)

            # Fetch result message
            if cursor.description:
                result = cursor.fetchone()
                if result:
                    logger.info(result[0])

        logger.info("✅ Migration completed successfully!")

        # Verify columns were added
        with conn.cursor() as cursor:
            cursor.execute("""
                SELECT column_name, data_type
                FROM information_schema.columns
                WHERE table_schema = %s
                AND table_name = 'posts'
                AND column_name IN ('photo_ocr', 'photo_descriptions', 'video_transcript')
                ORDER BY column_name;
            """, (db.schema,))

            columns = cursor.fetchall()
            if columns:
                logger.info("Verified new columns:")
                for col_name, col_type in columns:
                    logger.info(f"  - {col_name}: {col_type}")
            else:
                logger.warning("Could not verify columns (they may already exist)")

    except Exception as e:
        logger.error(f"❌ Migration failed: {e}")
        sys.exit(1)
    finally:
        db.close()


if __name__ == '__main__':
    run_migration()
