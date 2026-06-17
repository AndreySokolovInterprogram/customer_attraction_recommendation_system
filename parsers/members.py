"""
Members parser - collects group members (users)
Combines logic from collect_members.py and get_members_info.py
"""
import time
import random
from typing import List, Tuple, Optional, Dict, Any
from datetime import datetime

from vk.exceptions import VkAPIError

from parsers.base import BaseParser
from core.config import config
from core.state import MembersParserState


class MembersParser(BaseParser):
    """
    Parser for collecting group members

    Features:
    - Collects users from VK groups
    - Uses VKScript execute for batch processing
    - Falls back to direct API calls on errors
    - Automatic retry with reduced batch size
    - Saves both users and subscriptions
    """

    def __init__(self, test_limit: Optional[int] = None):
        """
        Initialize members parser

        Args:
            test_limit: Limit number of members per group (for testing)
        """
        super().__init__(test_limit=test_limit)
        self.parser_name = "members"

        self.batch_size_db = config.batch_size_db
        self.vk_sleep = config.vk_default_sleep  # Use same sleep as posts parser
        self.error_sleep = 10 * 60  # 10 minutes on critical errors

        self.users_buffer: List[Tuple] = []
        self.subs_buffer: List[Tuple] = []

        self.state = MembersParserState(self.state_manager)

        self.log("Members parser initialized")

    def get_groups_to_scrape(self) -> List[Tuple[int, str, int, int]]:
        """
        Get list of groups to scrape members from.

        Returns groups with their collected count and calculated start offset.
        If group already has members in DB, start_offset = collected_count (deferred collection).
        This allows skipping already collected members since they are sorted by ID.

        Returns:
            List of (group_id, group_name, members_count, start_offset) tuples
        """
        query = """
            SELECT
                g.id,
                g.name,
                g.members_count,
                COALESCE(s.collected_count, 0) AS collected_count
            FROM groups g
            LEFT JOIN (
                SELECT group_id, COUNT(*) AS collected_count
                FROM subscriptions
                GROUP BY group_id
            ) s ON g.id = s.group_id
            WHERE g.deactivated IS NULL
              AND g.members_scraped_at IS NULL
            ORDER BY g.members_count DESC
        """
        results = self.db.execute(query)

        if results:
            filtered = []
            for row in results:
                group_id, name, members_count, collected_count = row
                # Deferred collection: start from collected_count offset
                # This skips already collected members (sorted by ID)
                start_offset = collected_count if collected_count > 0 else 0
                
                if collected_count > 0:
                    self.log(
                        f"Group {group_id} ({name}): "
                        f"members={members_count}, collected={collected_count}, "
                        f"resuming from start_offset={start_offset}"
                    )
                else:
                    self.log(
                        f"Group {group_id} ({name}): "
                        f"members={members_count}, no previous collection"
                    )
                filtered.append((group_id, name, members_count, start_offset))
            self.log(f"Groups to scrape: {len(filtered)}")
            return filtered
        return []

    def flush_buffer(self):
        """Save users and subscriptions buffers to database"""
        if not self.users_buffer and not self.subs_buffer:
            return

        try:
            # Save users
            if self.users_buffer:
                self.db.bulk_upsert(
                    table='users',
                    columns=[
                        'id', 'first_name', 'last_name', 'maiden_name', 'domain', 'sex', 'bdate',
                        'city_id', 'country_id', 'home_town', 'relation', 'relation_partner_id',
                        'about', 'activities', 'interests', 'music', 'movies', 'tv',
                        'books', 'games', 'quotes', 'personal_political', 'personal_alcohol',
                        'personal_smoking', 'personal_religion', 'personal_people_main',
                        'personal_life_main', 'occupation_type', 'occupation_name',
                        'site', 'status', 'verified', 'followers_count', 'friends_count',
                        'pages_count', 'last_seen', 'platform', 'photo_max_url',
                        'is_closed', 'deactivated', 'career_json', 'universities_json',
                        'schools_json', 'relatives_json', 'scraped_at'
                    ],
                    data=self.users_buffer,
                    conflict_columns=['id'],
                    update_columns=[
                        'first_name', 'last_name', 'followers_count', 'last_seen'
                    ]
                )

            # Save subscriptions
            if self.subs_buffer:
                self.db.bulk_upsert(
                    table='subscriptions',
                    columns=['user_id', 'group_id', 'scraped_at'],
                    data=self.subs_buffer,
                    conflict_columns=['user_id', 'group_id'],
                    update_columns=['scraped_at']
                )

            self.users_buffer.clear()
            self.subs_buffer.clear()

        except Exception as e:
            self.log(f"Database error: {e}", "error")
            self.users_buffer.clear()
            self.subs_buffer.clear()

    def parse_user(self, user: Dict, group_id: int) -> Tuple[Optional[Tuple], Optional[Tuple]]:
        """
        Parse user object into database tuples

        Args:
            user: VK user object
            group_id: Group ID for subscription

        Returns:
            Tuple of (user_tuple, subscription_tuple)
        """
        if not isinstance(user, dict):
            return None, None

        user_id = user.get('id')
        if not user_id:
            return None, None

        # Parse bdate - keep as string for text column in DB
        bdate = user.get('bdate')
        valid_bdate = None
        if bdate and isinstance(bdate, str) and len(bdate.split('.')) == 3:
            # Validate format but keep as string
            try:
                datetime.strptime(bdate, "%d.%m.%Y")
                valid_bdate = bdate
            except:
                valid_bdate = None

        # Extract nested fields
        city = user.get('city', {}).get('id') if isinstance(user.get('city'), dict) else None
        country = user.get('country', {}).get('id') if isinstance(user.get('country'), dict) else None

        # Last seen
        last_seen_time = None
        platform = None
        if isinstance(user.get('last_seen'), dict):
            last_seen_time = datetime.fromtimestamp(user['last_seen'].get('time', 0))
            platform = user['last_seen'].get('platform')

        # User tuple (minimal data for members parser)
        user_tuple = (
            user_id,
            user.get('first_name'),
            user.get('last_name'),
            None,  # maiden_name
            user.get('domain'),
            user.get('sex'),
            valid_bdate,
            city,
            country,
            None,  # home_town
            None,  # relation
            None,  # relation_partner_id
            None,  # about
            None,  # activities
            None,  # interests
            None,  # music
            None,  # movies
            None,  # tv
            None,  # books
            None,  # games
            None,  # quotes
            None,  # personal_political
            None,  # personal_alcohol
            None,  # personal_smoking
            None,  # personal_religion
            None,  # personal_people_main
            None,  # personal_life_main
            None,  # occupation_type
            None,  # occupation_name
            user.get('site'),
            user.get('status'),
            bool(user.get('verified')),
            user.get('followers_count', 0),
            None,  # friends_count
            None,  # pages_count
            last_seen_time,
            platform,
            user.get('photo_max_orig'),
            bool(user.get('is_closed')),
            user.get('deactivated'),
            '[]',  # career_json
            '[]',  # universities_json
            '[]',  # schools_json
            '[]',  # relatives_json
            datetime.now()
        )

        # Subscription tuple
        sub_tuple = (user_id, group_id, datetime.now())

        return user_tuple, sub_tuple

    def parse_members_from_group(
        self,
        group_id: int,
        group_name: str,
        members_count: int,
        start_offset: int = 0
    ):
        """
        Parse members from a single group

        Args:
            group_id: VK group ID
            group_name: Group name for logging
            members_count: Total members count
            start_offset: Starting offset for resuming
        """
        self.log(f"Group: {group_name} (ID: {group_id}) | Members: {members_count}")

        if start_offset > 0:
            self.log(f"Resuming from offset: {start_offset}")

        # Local variables for test mode (guaranteed non-None)
        test_limit: int = self.test_limit if self.test_limit is not None else 0
        test_batch_size: int = self.test_batch_size if self.test_batch_size is not None else 1000

        # Apply test limit
        if self.test_mode:
            members_count = min(members_count, test_limit)
            self.log(f"🧪 TEST MODE: Limiting to {test_limit} members", "warning")

        offset = start_offset
        current_execute_batch = 5  # Start with safe 5 requests per execute
        max_execute_batch = 8  # Safe limit to avoid VK server 504 timeouts when fetching heavy user fields
        use_direct_api = False  # Flag for fallback mode

        # Fields to request
        fields = "sex,bdate,city,country,has_mobile,photo_max_orig,site,status,followers_count,last_seen,domain"

        try:
            while offset < members_count:
                members = []

                if not use_direct_api:
                    # In test mode, use smaller batches to test pagination
                    actual_count = test_batch_size if self.test_mode else 1000

                    # Try using VKScript execute for speed
                    code = f"""
                        var group_id = {group_id};
                        var start_offset = {offset};
                        var members = [];
                        var i = 0;
                        var batch_size = {current_execute_batch};

                        while (i < batch_size) {{
                            var current_offset = start_offset + (i * {actual_count});
                            var resp = API.groups.getMembers({{
                                "group_id": group_id,
                                "count": {actual_count},
                                "offset": current_offset,
                                "sort": "id_asc",
                                "v": "5.131",
                                "fields": "{fields}"
                            }});

                            if (resp) {{
                                if (resp.items) {{
                                    if (resp.items.length > 0) {{
                                        members = members + resp.items;
                                    }} else {{
                                        i = 999;
                                    }}
                                }} else {{
                                    i = 999;
                                }}
                            }} else {{
                                i = 999;
                            }}

                            if (i != 999) {{
                                i = i + 1;
                            }}
                        }}

                        return members;
                    """

                    try:
                        members = self.vk.execute(code, max_retries=2)

                        if not isinstance(members, list):
                            self.log("Execute returned non-list, switching to direct API", "warning")
                            use_direct_api = True
                            continue

                        # Gradually increase batch size on success (up to max 25)
                        if members and current_execute_batch < max_execute_batch:
                            current_execute_batch += 1

                    except VkAPIError as e:
                        if e.code == 9:
                            self.log("Flood Control on execute. Stopping execution.", "error")
                            raise
                        else:
                            self.log(f"Execute VKAPI error {e.code}: {e}, switching to direct API", "warning")
                            use_direct_api = True
                            continue
                    except Exception as e:
                        self.log(f"Execute error: {e}, switching to direct API", "warning")
                        use_direct_api = True
                        continue

                else:
                    # Direct API call (fallback)
                    actual_count = test_batch_size if self.test_mode else 1000

                    try:
                        resp = self.vk.groups_get_members(
                            group_id=group_id,
                            count=actual_count,
                            offset=offset,
                            fields=fields,
                            sort="id_asc"
                        )

                        if resp and 'items' in resp:
                            members = resp['items']

                            # Occasionally try to switch back to execute
                            if random.random() < 0.1:
                                use_direct_api = False
                                current_execute_batch = 5  # Start with safe value
                        else:
                            self.log("Direct API returned empty, ending group", "warning")
                            break

                    except VkAPIError as e:
                        if e.code == 9:
                            self.log("Flood Control on direct API. Stopping execution.", "error")
                            raise
                        else:
                            self.log(f"Direct API VKAPI error {e.code}: {e}", "error")
                            self.log(f"Sleeping for {self.error_sleep // 60} minutes...")
                            time.sleep(self.error_sleep)
                            continue
                    except Exception as e:
                        self.log(f"Direct API error: {e}", "error")
                        self.log(f"Sleeping for {self.error_sleep // 60} minutes...")
                        time.sleep(self.error_sleep)
                        continue

                # Process members
                if members:
                    for user in members:
                        user_tuple, sub_tuple = self.parse_user(user, group_id)
                        if user_tuple and sub_tuple:
                            self.users_buffer.append(user_tuple)
                            self.subs_buffer.append(sub_tuple)

                        # Check test limit
                        if self.test_mode and len(self.users_buffer) >= test_limit:
                            self.log(f"🧪 TEST MODE: Reached limit of {test_limit} members", "warning")
                            offset += len(members)
                            break

                    offset += len(members)

                    mode = "Direct" if use_direct_api else f"Execute(batch={current_execute_batch})"
                    print(f"\r   ⚡ Processed: {offset} / {members_count} ({mode})", end="")

                    # Flush buffer if needed
                    if len(self.users_buffer) >= self.batch_size_db:
                        self.flush_buffer()
                        self.state.last_group_id = group_id
                        self.state.offset = offset

                    # Break if test limit reached
                    if self.test_mode and len(self.users_buffer) >= test_limit:
                        break

                else:
                    # No more members
                    break

                time.sleep(self.vk_sleep + random.uniform(0, 1))

            # Success: final flush and mark group as completed
            self.flush_buffer()
            self.log(f"Group {group_name} completed. Collected offset: {offset}")
            self.db.execute("UPDATE groups SET members_scraped_at = NOW() WHERE id = %s", (group_id,))

            # Reset JSON state checkpoint
            self.state.last_group_id = None
            self.state.offset = 0

        except BaseException as e:
            # If interrupted or crashed, flush whatever we got and save checkpoint
            self.flush_buffer()
            self.state.last_group_id = group_id
            self.state.offset = offset
            self.log(f"Sc scraper execution paused/failed for group {group_id}: {e}. Progress saved at offset {offset}.", "warning")
            raise

    def run(self):
        """Run members parser"""
        # Ensure members_scraped_at column exists in groups table
        try:
            self.db.execute("ALTER TABLE groups ADD COLUMN IF NOT EXISTS members_scraped_at TIMESTAMP;")
        except Exception as e:
            self.log(f"Warning: could not add members_scraped_at column: {e}", "warning")

        groups = self.get_groups_to_scrape()
        self.log(f"Total groups in queue: {len(groups)}")

        last_group_id = self.state.last_group_id
        last_offset = self.state.offset

        for group_id, group_name, members_count, start_offset in groups:
            actual_start_offset = start_offset
            # If this was the group we crashed on, use max of DB count and state checkpoint
            if group_id == last_group_id:
                actual_start_offset = max(start_offset, last_offset)
                self.log(
                    f"Resuming group {group_id} ({group_name}) from max(db={start_offset}, state={last_offset}) -> offset={actual_start_offset}"
                )

            self.parse_members_from_group(
                group_id, group_name, members_count,
                start_offset=actual_start_offset
            )

        self.log("All groups processed")
