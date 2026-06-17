"""
Users profile enrichment parser
Collects full user information (interests, education, career, etc.)
Based on update_users_info.py
"""
import json
import time
from typing import List, Tuple, Optional, Dict, Any
from datetime import datetime

from parsers.base import BaseParser
from core.config import config
from core.state import UsersProfileParserState


class UsersProfileParser(BaseParser):
    """
    Parser for enriching user profiles with full information

    Features:
    - Collects detailed user data (interests, education, career, personal info)
    - Uses VKScript execute for batch processing
    - Processes users with missing data first
    - Automatic state management
    """

    def __init__(self, test_limit: Optional[int] = None):
        """
        Initialize users profile parser

        Args:
            test_limit: Limit number of users to enrich (for testing)
        """
        super().__init__(test_limit=test_limit)
        self.parser_name = "users_profile"

        self.users_per_execute = config.batch_size_users_execute
        self.sub_batch_size = 100  # Users per API call inside execute
        self.batch_size_db = config.batch_size_db

        self.users_buffer: List[Tuple] = []
        self.state = UsersProfileParserState(self.state_manager)

        self.log("Users profile enrichment parser initialized")

    def get_next_users_chunk(self, last_id: int, limit: int = 10000) -> List[int]:
        """
        Get chunk of user IDs that need enrichment

        Args:
            last_id: Last processed user ID
            limit: Maximum number of users

        Returns:
            List of user IDs
        """
        query = f"""
            SELECT id FROM users
            WHERE id > {last_id}
              AND photo_max_url IS NULL
            ORDER BY id ASC
            LIMIT {limit}
        """

        results = self.db.execute(query)
        return [row[0] for row in results] if results else []

    def flush_buffer(self):
        """Save users buffer to database"""
        if not self.users_buffer:
            return

        try:
            self.db.bulk_upsert(
                table='users',
                columns=[
                    'id', 'first_name', 'last_name', 'maiden_name', 'domain', 'sex', 'bdate',
                    'city_id', 'country_id', 'home_town', 'relation', 'relation_partner_id',
                    'about', 'activities', 'interests', 'music', 'movies', 'tv', 'books', 'games', 'quotes',
                    'personal_political', 'personal_alcohol', 'personal_smoking', 'personal_religion',
                    'personal_people_main', 'personal_life_main',
                    'occupation_type', 'occupation_name', 'site', 'status', 'verified',
                    'followers_count', 'friends_count', 'pages_count', 'last_seen', 'platform',
                    'photo_max_url', 'is_closed', 'deactivated',
                    'career_json', 'universities_json', 'schools_json', 'relatives_json', 'scraped_at'
                ],
                data=self.users_buffer,
                conflict_columns=['id'],
                update_columns=[
                    'first_name', 'last_name', 'maiden_name', 'domain', 'sex', 'bdate',
                    'city_id', 'country_id', 'home_town', 'relation', 'relation_partner_id',
                    'about', 'activities', 'interests', 'music', 'movies', 'tv', 'books', 'games', 'quotes',
                    'personal_political', 'personal_alcohol', 'personal_smoking', 'personal_religion',
                    'personal_people_main', 'personal_life_main',
                    'occupation_type', 'occupation_name', 'site', 'status', 'verified',
                    'followers_count', 'friends_count', 'pages_count', 'last_seen', 'platform',
                    'photo_max_url', 'is_closed', 'deactivated',
                    'career_json', 'universities_json', 'schools_json', 'relatives_json', 'scraped_at'
                ]
            )
            self.users_buffer.clear()

        except Exception as e:
            self.log(f"Database error: {e}", "error")
            self.users_buffer.clear()

    def parse_user(self, user: Dict) -> Optional[Tuple]:
        """
        Parse user object into database tuple

        Args:
            user: VK user object

        Returns:
            Tuple ready for database insertion or None if invalid
        """
        if not isinstance(user, dict):
            return None

        uid = user.get('id')
        if not uid:
            return None

        # Extract nested fields
        city_id = user.get('city', {}).get('id') if isinstance(user.get('city'), dict) else None
        country_id = user.get('country', {}).get('id') if isinstance(user.get('country'), dict) else None

        rel_partner = user.get('relation_partner')
        rel_partner_id = rel_partner.get('id') if isinstance(rel_partner, dict) else None

        personal = user.get('personal') or {}
        occup = user.get('occupation') or {}
        counters = user.get('counters') or {}

        # Last seen
        ls = user.get('last_seen') or {}
        ls_time = datetime.fromtimestamp(ls.get('time')) if ls.get('time') else None
        ls_plat = ls.get('platform')

        # JSON fields
        try:
            career = json.dumps(user.get('career', []), ensure_ascii=False) if user.get('career') else '[]'
            universities = json.dumps(user.get('universities', []), ensure_ascii=False) if user.get('universities') else '[]'
            schools = json.dumps(user.get('schools', []), ensure_ascii=False) if user.get('schools') else '[]'
            relatives = json.dumps(user.get('relatives', []), ensure_ascii=False) if user.get('relatives') else '[]'
        except:
            career = '[]'
            universities = '[]'
            schools = '[]'
            relatives = '[]'

        return (
            uid,
            user.get('first_name'),
            user.get('last_name'),
            user.get('maiden_name'),
            user.get('domain'),
            user.get('sex'),
            user.get('bdate'),
            city_id,
            country_id,
            user.get('home_town'),
            user.get('relation'),
            rel_partner_id,
            user.get('about'),
            user.get('activities'),
            user.get('interests'),
            user.get('music'),
            user.get('movies'),
            user.get('tv'),
            user.get('books'),
            user.get('games'),
            user.get('quotes'),
            personal.get('political'),
            personal.get('alcohol'),
            personal.get('smoking'),
            personal.get('religion'),
            personal.get('people_main'),
            personal.get('life_main'),
            occup.get('type'),
            occup.get('name'),
            user.get('site'),
            user.get('status'),
            bool(user.get('verified')),
            user.get('followers_count'),
            counters.get('friends'),
            counters.get('pages'),
            ls_time,
            ls_plat,
            user.get('photo_max_orig'),
            bool(user.get('is_closed')),
            user.get('deactivated'),
            career,
            universities,
            schools,
            relatives,
            datetime.now()
        )

    def process_execute_batch(self, user_ids_chunk: List[int]) -> bool:
        """
        Process batch of users using VKScript execute

        Args:
            user_ids_chunk: List of user IDs (up to 2500)

        Returns:
            True if successful, False on error
        """
        ids_str = ",".join(map(str, user_ids_chunk))

        # All fields to request
        fields = (
            "sex,bdate,city,country,home_town,relation,about,activities,interests,"
            "music,movies,tv,books,games,quotes,personal,occupation,site,status,"
            "verified,followers_count,counters,last_seen,photo_max_orig,domain,"
            "maiden_name,career,education,schools,relatives"
        )

        # Build VKScript code
        code = f"""
            var user_ids = [{ids_str}];
            var fields = "{fields}";
            var data = [];
            var i = 0;

            while (i < user_ids.length) {{
                var batch = user_ids.slice(i, i + {self.sub_batch_size});
                var resp = API.users.get({{
                    "user_ids": batch,
                    "fields": fields
                }});
                if (resp) {{
                    if (resp.length > 0) {{
                        data = data + resp;
                    }}
                }}
                i = i + {self.sub_batch_size};
            }}
            return data;
        """

        try:
            response = self.vk.execute(code, max_retries=3)

            if not isinstance(response, list):
                self.log(f"API returned non-list: {type(response)}", "warning")
                return False

            # Parse users
            for user in response:
                user_tuple = self.parse_user(user)
                if user_tuple:
                    self.users_buffer.append(user_tuple)

                # Check test limit
                if self.test_mode and len(self.users_buffer) >= self.test_limit:
                    break

            # Flush buffer if full
            if len(self.users_buffer) >= self.batch_size_db:
                self.flush_buffer()

            return True

        except Exception as e:
            self.log(f"Execute batch error: {e}", "error")
            return False

    def run(self):
        """Run users profile enrichment parser"""
        self.log("Starting user profile enrichment...")

        current_last_id = self.state.last_user_id
        self.log(f"Starting from user ID: {current_last_id}")

        total_processed = 0

        while True:
            # Get next chunk of users
            target_ids = self.get_next_users_chunk(current_last_id, limit=10000)

            if not target_ids:
                self.log("All users enriched!")
                break

            # Apply test limit
            if self.test_mode:
                remaining = self.test_limit - total_processed
                if remaining <= 0:
                    self.log(f"🧪 TEST MODE: Reached limit of {self.test_limit} users", "warning")
                    break
                if len(target_ids) > remaining:
                    target_ids = target_ids[:remaining]
                    self.log(f"🧪 TEST MODE: Limiting to {len(target_ids)} users (total: {total_processed + len(target_ids)})", "warning")

            self.log(f"Found {len(target_ids)} users to enrich")

            # Process in batches
            for i in range(0, len(target_ids), self.users_per_execute):
                batch = target_ids[i: i + self.users_per_execute]

                success = self.process_execute_batch(batch)

                if success:
                    last_id_in_batch = batch[-1]
                    current_last_id = last_id_in_batch
                    self.state.last_user_id = last_id_in_batch

                    print(f"\r   👤 Processed: {len(batch)} | Last ID: {last_id_in_batch}", end="")
                    time.sleep(0.5)
                else:
                    self.log(f"Batch failed (IDs {batch[0]}-{batch[-1]}), retrying...", "warning")
                    time.sleep(config.vk_error_sleep)

            # Flush remaining buffer
            self.flush_buffer()
            print()  # New line after progress

            total_processed += len(target_ids)

        self.log("User profile enrichment completed")
