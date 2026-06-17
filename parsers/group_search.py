"""
Group search parser - searches for VK groups by keywords and filters them using Gemini API
"""
import time
import json
import logging
import os
from typing import List, Tuple, Optional, Dict, Any
from datetime import datetime

from pydantic import BaseModel, Field
from google import genai
from google.genai import types

from parsers.base import BaseParser
from core.config import config

logger = logging.getLogger(__name__)


class GroupVerification(BaseModel):
    id: int
    is_delivery: bool
    reason: str


class VerificationResponse(BaseModel):
    results: List[GroupVerification]


class VKGroupSearchParser(BaseParser):
    """
    Parser for searching VK groups and verifying them as food/grocery delivery using Gemini
    """

    def __init__(self, keywords: Optional[List[str]] = None, target_count: int = 1000):
        """
        Initialize the group search parser

        Args:
            keywords: List of keywords to search for
            target_count: Total target count of verified groups to add
        """
        super().__init__()
        self.parser_name = "group_search"
        self.target_count = target_count

        # Default keywords focused on food and grocery delivery
        self.keywords = keywords or [
            "доставка еды",
            "доставка суши",
            "доставка пиццы",
            "доставка роллов",
            "доставка продуктов",
            "доставка бургеров",
            "доставка шашлыка",
            "доставка обедов",
            "доставка пирогов",
            "заказ еды",
            "доставка еды ресторан",
            "доставка пиццы суши"
        ]

        self.vk_sleep = config.vk_default_sleep

        # Initialize Gemini client
        api_key = config.gemini_api_key or os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY is not configured in .env or environment variables.")
        self.gemini_client = genai.Client(api_key=api_key)
        self.gemini_model = "gemini-3.5-flash"

        self.log(f"VKGroupSearchParser initialized. Keywords: {self.keywords}, Target: {self.target_count}")

    def get_existing_group_ids(self) -> set:
        """Get set of group IDs already present in the database to avoid duplicates"""
        query = "SELECT id FROM groups"
        try:
            results = self.db.execute(query)
            return {row[0] for row in results} if results else set()
        except Exception as e:
            self.log(f"Error fetching existing groups from DB: {e}", "warning")
            return set()

    def search_vk_groups(self, query: str, count: int = 500, offset: int = 0) -> List[Dict[str, Any]]:
        """
        Search groups in VK by a specific query string

        Args:
            query: The search term
            count: Number of groups to fetch
            offset: Offset for search pagination

        Returns:
            List of raw group objects from VK API
        """
        self.log(f"Searching VK groups for query '{query}' with offset={offset}...")
        fields = "description,status,site,members_count,verified,is_closed,type"
        try:
            # groups.search API call
            response = self.vk.call('groups.search', {
                'q': query,
                'count': count,
                'offset': offset,
                'fields': fields
            })
            
            # The search API returns a dictionary with 'count' and 'items'
            if isinstance(response, dict) and 'items' in response:
                return response['items']
            elif isinstance(response, list):
                return response
            return []
        except Exception as e:
            self.log(f"VK API search error for '{query}': {e}", "error")
            return []

    def verify_groups_with_gemini(self, groups: List[Dict[str, Any]]) -> List[int]:
        """
        Send a batch of up to 100 groups to Gemini for food/grocery delivery verification

        Args:
            groups: List of VK group dicts

        Returns:
            List of verified group IDs
        """
        if not groups:
            return []

        # Prepare simple representations of groups to keep prompt size small
        simplified_groups = []
        for g in groups:
            simplified_groups.append({
                "id": g.get("id"),
                "name": g.get("name", "")[:100],
                "screen_name": g.get("screen_name", "")[:50],
                "status": g.get("status", "")[:100],
                "description": g.get("description", "")[:200]
            })

        prompt = f"""You are an AI content analyzer. Analyze the following list of VKontakte (VK) groups.
For each group, determine if it represents a food, grocery, or restaurant delivery service (e.g. pizza, sushi, rolls, burgers, restaurant delivery, lunch box delivery, healthy meal prep, supermarket/grocery delivery, etc.).
Strictly exclude: general goods delivery, flower delivery, clothes, logistics/freight delivery, courier job offers, blogs about food, or recipes.
The group MUST be a service that delivers prepared food or groceries directly to customers.

Groups to analyze:
{json.dumps(simplified_groups, ensure_ascii=False)}
"""

        self.log(f"Sending batch of {len(groups)} groups to Gemini for verification...")
        max_retries = 3
        backoff = 5
        for attempt in range(max_retries):
            try:
                response = self.gemini_client.models.generate_content(
                    model=self.gemini_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=VerificationResponse,
                    ),
                )

                verified_ids = []
                if response.parsed and hasattr(response.parsed, 'results'):
                    for result in response.parsed.results:
                        if result.is_delivery:
                            verified_ids.append(result.id)
                            logger.debug(f"Verified group {result.id}: {result.reason}")
                
                self.log(f"Gemini verification finished. Verified {len(verified_ids)} out of {len(groups)} groups.")
                return verified_ids

            except Exception as e:
                self.log(f"Gemini API verification error on attempt {attempt + 1}/{max_retries}: {e}", "warning")
                if attempt < max_retries - 1:
                    time.sleep(backoff)
                    backoff *= 2
                else:
                    self.log(f"All {max_retries} verification attempts failed.", "error")
                    return []

    def parse_vk_date(self, date_str: Any) -> Optional[str]:
        """Parse VK date into standard format"""
        if not date_str:
            return None
        if isinstance(date_str, int):
            return datetime.fromtimestamp(date_str).strftime('%Y-%m-%d')
        if len(str(date_str)) == 8:
            try:
                d = str(date_str)
                return f"{d[0:4]}-{d[4:6]}-{d[6:8]}"
            except:
                return None
        return None

    def get_max_cover_url(self, cover_obj: Optional[Dict]) -> Optional[str]:
        """Extract URL of largest cover image"""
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

    def prepare_group_tuple(self, group: Dict[str, Any]) -> Tuple:
        """Prepare group dict into db insertion tuple"""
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
            group.get('city', {}).get('id') if isinstance(group.get('city'), dict) else group.get('city_id'),
            group.get('country', {}).get('id') if isinstance(group.get('country'), dict) else group.get('country_id'),
            start_date,
            bool(group.get('market', {}).get('enabled', 0)) if isinstance(group.get('market'), dict) else bool(group.get('market_enabled', 0)),
            counters.get('photos', 0),
            counters.get('videos', 0),
            counters.get('topics', 0),
            counters.get('docs', 0),
            cover_url,
            group.get('photo_200') or group.get('photo_max') or group.get('photo_max_url'),
            datetime.now()
        )

    def save_verified_groups(self, groups: List[Dict[str, Any]]):
        """Save list of verified groups to the database"""
        if not groups:
            return

        data = [self.prepare_group_tuple(g) for g in groups]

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
                conflict_columns=['id'],
                update_columns=[
                    'name', 'screen_name', 'type', 'is_closed', 'deactivated',
                    'members_count', 'description', 'status', 'site', 'verified',
                    'age_limits', 'city_id', 'country_id', 'start_date', 'market_enabled',
                    'counters_photos', 'counters_videos', 'counters_topics', 'counters_docs',
                    'cover_url', 'photo_max_url', 'scraped_at'
                ]
            )
            self.log(f"Saved {len(groups)} verified groups to database.")
            for g in groups:
                url = f"https://vk.com/{g.get('screen_name') or f'club{g.get('id')}'}"
                self.log(f"[ADDED] Group: '{g.get('name')}' | URL: {url} | ID: {g.get('id')}")
        except Exception as e:
            self.log(f"Database error while saving groups: {e}", "error")

    def run(self):
        """Run the group search and verification pipeline"""
        existing_ids = self.get_existing_group_ids()
        self.log(f"Found {len(existing_ids)} groups already in the database.")

        saved_count = 0
        
        # We will loop through the keywords and retrieve search results
        for keyword in self.keywords:
            if saved_count >= self.target_count:
                break

            self.log(f"Processing keyword: '{keyword}'...")
            
            # VK API search offset pagination
            # A single keyword can fetch up to 1000 items in total
            offset = 0
            count_per_request = 500
            
            while offset < 1000:
                if saved_count >= self.target_count:
                    break

                groups = self.search_vk_groups(keyword, count=count_per_request, offset=offset)
                if not groups:
                    self.log(f"No more groups found for keyword '{keyword}' at offset={offset}.")
                    break

                # Filter out groups that are already in the DB or duplicates in this run
                new_groups = []
                seen_ids_in_batch = set()
                for g in groups:
                    gid = g.get('id')
                    if gid and gid not in existing_ids and gid not in seen_ids_in_batch:
                        new_groups.append(g)
                        seen_ids_in_batch.add(gid)
                
                self.log(f"Fetched {len(groups)} groups, {len(new_groups)} are new (not in DB).")

                # Verify groups in batches of 100
                batch_size = 100
                for i in range(0, len(new_groups), batch_size):
                    if saved_count >= self.target_count:
                        break

                    batch = new_groups[i:i + batch_size]
                    verified_ids = self.verify_groups_with_gemini(batch)
                    
                    verified_groups = [g for g in batch if g.get('id') in verified_ids]
                    
                    if verified_groups:
                        # Save verified groups
                        self.save_verified_groups(verified_groups)
                        saved_count += len(verified_groups)
                        
                        # Add newly saved IDs to existing_ids to prevent duplicates
                        for vg in verified_groups:
                            existing_ids.add(vg['id'])
                            
                        self.log(f"Progress: {saved_count} / {self.target_count} verified groups saved.")

                    # Respect rate limits and sleep slightly between Gemini calls
                    time.sleep(1.0)

                # Move offset forward
                offset += count_per_request
                time.sleep(self.vk_sleep)

        self.log(f"Group search completed. Total verified groups added: {saved_count}")
