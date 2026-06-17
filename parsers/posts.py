"""
Posts parser - collects posts from groups and user walls
Combines logic from collect_group_post.py and collect_users_post.py
"""
import time
import json
from typing import List, Tuple, Optional, Dict, Any
from datetime import datetime, timedelta

from parsers.base import BaseParser
from core.config import config
from core.state import PostsParserState, UserPostsParserState


class PostsParser(BaseParser):
    """
    Parser for collecting posts from VK groups

    Features:
    - Collects posts from groups for last N days
    - Handles pinned posts correctly
    - Extracts media URLs (photos, videos)
    - Automatic state management
    - Dynamic batch size adjustment on errors
    """

    def __init__(self, days_to_scrape: Optional[int] = None, test_limit: Optional[int] = None, all_posts: bool = False):
        """
        Initialize posts parser

        Args:
            days_to_scrape: Number of days to collect posts (default from config)
            test_limit: Limit number of posts per group (for testing)
            all_posts: If True, collect all posts without date limit (sets cutoff to 2000-01-01)
        """
        super().__init__(test_limit=test_limit)
        self.parser_name = "posts"

        self.days_to_scrape = days_to_scrape or config.posts_days_to_scrape
        self.all_posts = all_posts

        # Determine cutoff date based on mode
        if self.test_mode:
            self.cutoff_date = datetime(2015, 1, 1)  # Far in the past for testing
            self.log("🧪 TEST MODE: Cutoff date set to 2015-01-01 (collect all posts)", "warning")
        elif self.all_posts:
            self.cutoff_date = datetime(2000, 1, 1)  # Collect ALL posts
            self.log("📜 ALL POSTS MODE: Cutoff date set to 2000-01-01 (no date limit)", "warning")
        else:
            self.cutoff_date = datetime.now() - timedelta(days=self.days_to_scrape)

        self.max_posts_limit = config.max_posts_per_group

        self.batch_size_db = config.batch_size_db
        self.batch_size_execute = config.batch_size_posts_execute
        self.vk_sleep = config.vk_default_sleep

        self.posts_buffer: List[Tuple] = []
        self.state = PostsParserState(self.state_manager)

        self.log(f"Cutoff date: {self.cutoff_date.strftime('%Y-%m-%d')}")

    def get_groups_from_db(self) -> List[Tuple[int, str]]:
        """
        Get list of active groups from database

        Returns:
            List of (group_id, group_name) tuples
        """
        query = """
            SELECT id, name FROM groups
            WHERE deactivated IS NULL
            ORDER BY id ASC
        """
        results = self.db.execute(query)
        return results if results else []

    def flush_buffer(self):
        """Save posts buffer to database"""
        if not self.posts_buffer:
            return

        # Remove duplicates (keep last version)
        unique_map = {}
        for post in self.posts_buffer:
            key = (post[1], post[0])  # (owner_id, id)
            unique_map[key] = post

        unique_posts = list(unique_map.values())

        try:
            self.db.bulk_upsert(
                table='posts',
                columns=[
                    'id', 'owner_id', 'owner_type', 'from_id', 'text', 'date', 'post_type',
                    'is_pinned', 'marked_as_ads',
                    'likes_count', 'views_count', 'reposts_count', 'comments_count',
                    'is_copy', 'copy_owner_id', 'copy_post_id', 'copy_text',
                    'has_photo', 'has_video', 'has_audio', 'has_link',
                    'photo_urls', 'video_urls',
                    'attachments', 'scraped_at'
                ],
                data=unique_posts,
                conflict_columns=['owner_id', 'id'],
                update_columns=[
                    'text', 'post_type', 'is_pinned', 'marked_as_ads',
                    'likes_count', 'views_count', 'reposts_count', 'comments_count',
                    'is_copy', 'copy_owner_id', 'copy_post_id', 'copy_text',
                    'has_photo', 'has_video', 'has_audio', 'has_link',
                    'photo_urls', 'video_urls', 'attachments', 'scraped_at'
                ]
            )
            self.posts_buffer.clear()

        except Exception as e:
            self.log(f"Database error: {e}", "error")
            self.posts_buffer.clear()

    def extract_media_urls(self, attachments: List[Dict]) -> Tuple[Optional[str], Optional[str], bool, bool, bool, bool]:
        """
        Extract media URLs and flags from attachments

        Args:
            attachments: List of VK attachment objects

        Returns:
            Tuple of (photo_urls, video_urls, has_photo, has_video, has_audio, has_link)
        """
        photo_urls_list = []
        video_urls_list = []
        has_photo = False
        has_video = False
        has_audio = False
        has_link = False

        for att in attachments:
            att_type = att.get('type')

            if att_type == 'photo':
                has_photo = True
                sizes = att.get('photo', {}).get('sizes', [])
                if sizes:
                    best_size = max(sizes, key=lambda x: x.get('width', 0))
                    photo_urls_list.append(best_size.get('url'))

            elif att_type == 'video':
                has_video = True
                video = att.get('video', {})
                v_owner = video.get('owner_id')
                v_id = video.get('id')
                if v_owner and v_id:
                    video_urls_list.append(f"https://vk.com/video{v_owner}_{v_id}")

            elif att_type == 'audio':
                has_audio = True

            elif att_type == 'link':
                has_link = True

        photos_str = ", ".join(photo_urls_list) if photo_urls_list else None
        videos_str = ", ".join(video_urls_list) if video_urls_list else None

        return photos_str, videos_str, has_photo, has_video, has_audio, has_link

    def parse_post(self, post: Dict, owner_id: int, owner_type: str) -> Tuple:
        """
        Parse single post object into database tuple

        Args:
            post: VK post object
            owner_id: Wall owner ID
            owner_type: 'group' or 'user'

        Returns:
            Tuple ready for database insertion
        """
        post_ts = post.get('date', 0)
        post_date = datetime.fromtimestamp(post_ts)

        # Extract attachments
        attachments = post.get('attachments', [])
        photo_urls, video_urls, has_photo, has_video, has_audio, has_link = \
            self.extract_media_urls(attachments)

        try:
            atts_json = json.dumps(attachments, ensure_ascii=False)
        except:
            atts_json = '[]'

        # Copy history (reposts)
        copy_history = post.get('copy_history', [])
        is_copy = len(copy_history) > 0
        copy_owner_id = copy_history[0].get('owner_id') if is_copy else None
        copy_post_id = copy_history[0].get('id') if is_copy else None
        copy_text = copy_history[0].get('text') if is_copy else None

        return (
            post.get('id'),
            owner_id,
            owner_type,
            post.get('from_id'),
            post.get('text', ''),
            post_date,
            post.get('post_type', 'post'),
            bool(post.get('is_pinned', 0)),
            bool(post.get('marked_as_ads', 0)),
            post.get('likes', {}).get('count', 0),
            post.get('views', {}).get('count', 0),
            post.get('reposts', {}).get('count', 0),
            post.get('comments', {}).get('count', 0),
            is_copy, copy_owner_id, copy_post_id, copy_text,
            has_photo, has_video, has_audio, has_link,
            photo_urls, video_urls,
            atts_json,
            datetime.now()
        )

    def parse_group_posts(self, group_id: int, group_name: str, start_offset: int = 0):
        """
        Parse posts from a single group

        Args:
            group_id: VK group ID
            group_name: Group name for logging
            start_offset: Starting offset for resuming
        """
        self.log(f"Group: {group_name} (ID: {group_id})")

        owner_id = -group_id
        offset = start_offset
        stop_scraping = False
        saved_count = 0
        current_batch_size = self.batch_size_execute
        real_total_count = None

        # Apply test limit
        max_posts = self.test_limit if self.test_mode else self.max_posts_limit
        if self.test_mode:
            self.log(f"🧪 TEST MODE: Limiting to {self.test_limit} posts", "warning")

        while not stop_scraping and offset < max_posts:
            if real_total_count and offset >= real_total_count:
                print(f"\r   🏁 End of feed ({offset} >= {real_total_count})")
                break

            # In test mode, use smaller batches to test pagination
            actual_count = self.test_batch_size if self.test_mode else 100

            # Build VKScript code
            code = f"""
                var group_id = {owner_id};
                var start_offset = {offset};
                var posts = [];
                var i = 0;
                var batch_size = {current_batch_size};
                var total_count = 0;

                while (i < batch_size) {{
                    var current_offset = start_offset + (i * {actual_count});
                    var resp = API.wall.get({{
                        "owner_id": group_id,
                        "count": {actual_count},
                        "offset": current_offset,
                        "extended": 0
                    }});

                    if (resp) {{
                        if (resp.items) {{
                            if (resp.items.length > 0) {{
                                posts = posts + resp.items;
                            }}
                        }}
                        if (resp.count) {{
                            total_count = resp.count;
                        }}
                    }}
                    i = i + 1;
                }}
                return {{
                    "items": posts,
                    "total_count": total_count
                }};
            """

            try:
                response_data = self.vk.execute(code)

                if not response_data:
                    break

                items = response_data.get('items', [])
                batch_total = response_data.get('total_count', 0)

                if batch_total > 0:
                    real_total_count = batch_total

                if not items:
                    break

                last_date = None
                added_in_batch = 0

                for post in items:
                    if not isinstance(post, dict):
                        continue

                    post_ts = post.get('date', 0)
                    post_date = datetime.fromtimestamp(post_ts)
                    is_pinned = bool(post.get('is_pinned', 0))

                    # Check cutoff date
                    if post_date < self.cutoff_date:
                        if is_pinned:
                            continue  # Skip old pinned posts
                        else:
                            stop_scraping = True
                            break

                    # Parse and buffer post
                    post_tuple = self.parse_post(post, owner_id, 'group')
                    self.posts_buffer.append(post_tuple)
                    saved_count += 1
                    added_in_batch += 1
                    last_date = post_date

                    # Check test limit
                    if self.test_mode and saved_count >= self.test_limit:
                        self.log(f"🧪 TEST MODE: Reached limit of {self.test_limit} posts", "warning")
                        stop_scraping = True
                        break

                offset += len(items)

                # Progress output
                total_str = str(real_total_count) if real_total_count else "?"
                date_str = last_date.strftime('%Y-%m-%d') if last_date else "?"
                print(f"\r   ⚡ Progress: {offset}/{total_str} | Saved: {saved_count} | Last: {date_str}", end="")

                # Flush buffer if needed
                if len(self.posts_buffer) >= self.batch_size_db or stop_scraping:
                    self.flush_buffer()
                    if not stop_scraping:
                        self.state.last_group_id = group_id
                        self.state.offset = offset

                # Detect infinite loop on pinned posts
                if items and added_in_batch == 0 and not stop_scraping:
                    if real_total_count and offset > real_total_count + 100:
                        self.log("Infinite loop detected, breaking", "warning")
                        break

                time.sleep(self.vk_sleep)

            except Exception as e:
                self.log(f"Error: {e}", "warning")

                # Reduce batch size on error
                if current_batch_size == 5:
                    current_batch_size = 3
                elif current_batch_size == 3:
                    current_batch_size = 1
                else:
                    offset += 100

                time.sleep(config.vk_error_sleep)
                continue

        # Final flush
        self.flush_buffer()
        print(f"\n✅ Group {group_name} done. Saved: {saved_count}")
        self.state.last_group_id = None
        self.state.offset = 0

    def run(self):
        """Run group posts parser"""
        groups = self.get_groups_from_db()
        self.log(f"Total groups: {len(groups)}")

        last_group_id = self.state.last_group_id
        last_offset = self.state.offset
        found_start = last_group_id is None

        for group_id, group_name in groups:
            if not found_start:
                if group_id == last_group_id:
                    found_start = True
                    self.parse_group_posts(group_id, group_name, start_offset=last_offset)
                continue

            self.parse_group_posts(group_id, group_name, start_offset=0)


class UserPostsParser(PostsParser):
    """
    Parser for collecting posts from user walls

    Features:
    - Collects posts from open user profiles
    - Filters by date (last N days)
    - Dynamic batch size for VKScript execute
    - Automatic recovery from errors
    """

    def __init__(self, days_to_scrape: Optional[int] = None, test_limit: Optional[int] = None, all_posts: bool = False):
        """
        Initialize user posts parser

        Args:
            days_to_scrape: Number of days to collect posts
            test_limit: Limit number of posts per user (for testing)
            all_posts: If True, collect all posts without date limit
        """
        super().__init__(days_to_scrape=days_to_scrape, test_limit=test_limit, all_posts=all_posts)
        self.parser_name = "user_posts"

        self.days_to_scrape = days_to_scrape or config.posts_days_to_scrape
        self.all_posts = all_posts

        # Determine cutoff date based on mode
        if self.test_mode:
            self.cutoff_date = datetime(2015, 1, 1)  # Far in the past for testing
            self.log("🧪 TEST MODE: Cutoff date set to 2015-01-01 (collect all posts)", "warning")
        elif self.all_posts:
            self.cutoff_date = datetime(2000, 1, 1)  # Collect ALL posts
            self.log("📜 ALL POSTS MODE: Cutoff date set to 2000-01-01 (no date limit)", "warning")
        else:
            self.cutoff_date = datetime.now() - timedelta(days=self.days_to_scrape)

        self.max_posts_per_user = self.test_limit if self.test_mode else config.max_posts_per_user
        self.max_users_per_batch = 25

        self.batch_size_db = config.batch_size_db
        self.vk_sleep = config.vk_default_sleep

        self.posts_buffer: List[Tuple] = []
        self.state = UserPostsParserState(self.state_manager)

        self.log(f"Cutoff date: {self.cutoff_date.strftime('%Y-%m-%d')}")

    def get_users_chunk(self, limit: int = 2000) -> List[int]:
        """
        Get chunk of user IDs to process

        Args:
            limit: Maximum number of users

        Returns:
            List of user IDs
        """
        last_id = self.state.last_user_id

        query = f"""
            SELECT id FROM users
            WHERE id > {last_id}
              AND is_closed = FALSE
              AND deactivated IS NULL
            ORDER BY id ASC
            LIMIT {limit}
        """

        results = self.db.execute(query)
        return [row[0] for row in results] if results else []

    def flush_buffer(self):
        """Save posts buffer to database"""
        if not self.posts_buffer:
            return

        # Remove duplicates
        unique_map = {}
        for post in self.posts_buffer:
            key = (post[1], post[0])  # (owner_id, id)
            unique_map[key] = post

        unique_posts = list(unique_map.values())

        try:
            self.db.bulk_upsert(
                table='posts',
                columns=[
                    'id', 'owner_id', 'owner_type', 'from_id', 'text', 'date', 'post_type',
                    'is_pinned', 'marked_as_ads',
                    'likes_count', 'views_count', 'reposts_count', 'comments_count',
                    'is_copy', 'copy_owner_id', 'copy_post_id', 'copy_text',
                    'has_photo', 'has_video', 'has_audio', 'has_link',
                    'photo_urls', 'video_urls',
                    'attachments', 'scraped_at'
                ],
                data=unique_posts,
                conflict_columns=['owner_id', 'id'],
                update_columns=[
                    'text', 'post_type', 'is_pinned', 'marked_as_ads',
                    'likes_count', 'views_count', 'reposts_count', 'comments_count',
                    'is_copy', 'copy_owner_id', 'copy_post_id', 'copy_text',
                    'has_photo', 'has_video', 'has_audio', 'has_link',
                    'photo_urls', 'video_urls', 'attachments', 'scraped_at'
                ]
            )
            self.posts_buffer.clear()

        except Exception as e:
            self.log(f"Database error: {e}", "error")
            self.posts_buffer.clear()

    def process_users_batch(self, user_ids: List[int]) -> bool:
        """
        Process batch of users using VKScript execute

        Args:
            user_ids: List of user IDs

        Returns:
            True if successful, False on error
        """
        ids_str = ",".join(map(str, user_ids))

        code = f"""
            var user_ids = [{ids_str}];
            var all_posts = [];
            var i = 0;

            while (i < user_ids.length) {{
                var uid = user_ids[i];
                var resp = API.wall.get({{
                    "owner_id": uid,
                    "count": {self.max_posts_per_user},
                    "extended": 0
                }});

                if (resp) {{
                    if (resp.items) {{
                        if (resp.items.length > 0) {{
                            all_posts = all_posts + resp.items;
                        }}
                    }}
                }}
                i = i + 1;
            }}
            return all_posts;
        """

        try:
            items = self.vk.execute(code)

            if items is None:
                items = []

            saved_local = 0

            for post in items:
                if not isinstance(post, dict):
                    continue

                post_ts = post.get('date', 0)
                post_date = datetime.fromtimestamp(post_ts)

                # Filter by date
                if post_date < self.cutoff_date:
                    continue

                # Parse post
                owner_id = post.get('owner_id')
                post_tuple = self._parse_user_post(post, owner_id)
                self.posts_buffer.append(post_tuple)
                saved_local += 1

                # Check test limit (per user)
                if self.test_mode and saved_local >= self.test_limit * len(user_ids):
                    break

            # Flush if buffer is full
            if len(self.posts_buffer) >= self.batch_size_db:
                self.flush_buffer()

            print(f"\r   👤 Batch {len(user_ids)} users | Fresh posts: {saved_local}", end="")
            return True

        except Exception as e:
            self.log(f"Batch error: {e}", "warning")
            return False

    def _parse_user_post(self, post: Dict, owner_id: int) -> Tuple:
        """Parse user post into database tuple"""
        post_ts = post.get('date', 0)
        post_date = datetime.fromtimestamp(post_ts)

        attachments = post.get('attachments', [])
        photo_urls, video_urls, has_photo, has_video, has_audio, has_link = \
            self.extract_media_urls(attachments)

        try:
            atts_json = json.dumps(attachments, ensure_ascii=False)
        except:
            atts_json = '[]'

        copy_history = post.get('copy_history', [])
        is_copy = len(copy_history) > 0
        copy_owner_id = copy_history[0].get('owner_id') if is_copy else None
        copy_post_id = copy_history[0].get('id') if is_copy else None
        copy_text = copy_history[0].get('text') if is_copy else None

        return (
            post.get('id'),
            owner_id,
            'user',
            post.get('from_id'),
            post.get('text', ''),
            post_date,
            post.get('post_type', 'post'),
            bool(post.get('is_pinned', 0)),
            bool(post.get('marked_as_ads', 0)),
            post.get('likes', {}).get('count', 0),
            post.get('views', {}).get('count', 0),
            post.get('reposts', {}).get('count', 0),
            post.get('comments', {}).get('count', 0),
            is_copy, copy_owner_id, copy_post_id, copy_text,
            has_photo, has_video, has_audio, has_link,
            photo_urls, video_urls,
            atts_json, datetime.now()
        )

    def run(self):
        """Run user posts parser"""
        self.log("Starting user posts collection...")

        current_batch_size = self.max_users_per_batch

        while True:
            chunk_size = 2000
            target_ids = self.get_users_chunk(limit=chunk_size)

            if not target_ids:
                self.log("All users processed!")
                break

            self.log(f"Loaded queue: {len(target_ids)} users (starting from ID {target_ids[0]})")

            i = 0
            while i < len(target_ids):
                batch_ids = target_ids[i: i + current_batch_size]

                success = self.process_users_batch(batch_ids)

                if success:
                    i += len(batch_ids)

                    # Save state
                    self.state.last_user_id = batch_ids[-1]

                    # Increase batch size gradually
                    if current_batch_size < self.max_users_per_batch:
                        current_batch_size += 1

                    time.sleep(self.vk_sleep)

                else:
                    # Error - reduce batch size
                    self.log(f"Batch failed, reducing load...", "warning")

                    if current_batch_size > 5:
                        current_batch_size = 5
                    elif current_batch_size > 1:
                        current_batch_size = 1
                    else:
                        # Skip problematic user
                        self.log(f"Skipping user ID {batch_ids[0]}", "warning")
                        i += 1
                        self.state.last_user_id = batch_ids[0]

                    time.sleep(config.vk_error_sleep)

            # Flush remaining posts
            self.flush_buffer()
