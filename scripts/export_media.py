#!/usr/bin/env python3
"""
Export media URLs from posts that need processing
Generates CSV file for Google Colab processing
"""
import csv
import sys
from pathlib import Path

# Add parent directory to path to import core modules
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.db import db
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def export_media_queue(output_file: str = 'data/media_to_process.csv'):
    """
    Export posts with unprocessed media to CSV

    Query logic:
    - Select posts where photo_urls is not NULL AND photo_descriptions is NULL
    - OR video_urls is not NULL AND video_transcript is NULL
    """
    query = """
        SELECT
            owner_id,
            id,
            photo_urls,
            video_urls
        FROM posts
        WHERE
            (photo_urls IS NOT NULL AND photo_descriptions IS NULL)
            OR (video_urls IS NOT NULL AND video_transcript IS NULL)
        ORDER BY date DESC;
    """

    try:
        logger.info(f"Connecting to database (schema: {db.schema})")
        conn = db.get_connection()

        with conn.cursor() as cursor:
            cursor.execute(query)
            rows = cursor.fetchall()

        if not rows:
            logger.warning("No posts found that need media processing")
            return

        logger.info(f"Found {len(rows)} posts with unprocessed media")

        # Write to CSV
        output_path = Path(output_file)
        with open(output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['owner_id', 'post_id', 'photo_urls', 'video_urls'])
            writer.writerows(rows)

        logger.info(f"✅ Exported to: {output_path.absolute()}")

        # Statistics
        photos_count = sum(1 for row in rows if row[2])
        videos_count = sum(1 for row in rows if row[3])
        logger.info(f"Posts with photos: {photos_count}")
        logger.info(f"Posts with videos: {videos_count}")

    except Exception as e:
        logger.error(f"❌ Export failed: {e}")
        sys.exit(1)
    finally:
        db.close()


if __name__ == '__main__':
    output_file = sys.argv[1] if len(sys.argv) > 1 else 'media_to_process.csv'
    export_media_queue(output_file)
