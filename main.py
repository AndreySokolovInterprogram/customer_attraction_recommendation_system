#!/usr/bin/env python3
"""
VK Parser - Main CLI Entry Point

Unified command-line interface for all VK data collection and processing tasks.
"""
import sys

# Reconfigure stdout/stderr to avoid UnicodeEncodeError on Windows terminals with non-UTF-8 encodings
if hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(errors='replace')
    except Exception:
        pass
if hasattr(sys.stderr, 'reconfigure'):
    try:
        sys.stderr.reconfigure(errors='replace')
    except Exception:
        pass

import argparse
import logging
from datetime import datetime

from vk.exceptions import VkAPIError
from core.config import config
from core.db import db
from core.state import state_manager

# Parsers
from parsers.groups import GroupsParser, GroupsInitializer
from parsers.members import MembersParser
from parsers.posts import PostsParser, UserPostsParser
from parsers.users_profile import UsersProfileParser
from parsers.group_search import VKGroupSearchParser

# Processors
from processors.analytics import UserProfileFilter, GroupAccessChecker, UserStatistics
from processors.cleanup import GroupsCleaner, PostsCleaner, DatabaseCleaner

import pandas as pd
from pathlib import Path

# Setup logging
def setup_logging(level: str = "INFO"):
    """Configure logging"""
    log_format = '%(asctime)s [%(levelname)s] %(name)s: %(message)s'
    date_format = '%Y-%m-%d %H:%M:%S'

    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format=log_format,
        datefmt=date_format,
        handlers=[
            logging.FileHandler(config.log_file, encoding='utf-8'),
            logging.StreamHandler(sys.stdout)
        ]
    )


def cmd_init_db(args):
    """Initialize database schema"""
    print("🛠 Initializing database schema...")
    db.create_schema()
    print("✅ Database schema created successfully")


def cmd_init_groups(args):
    """Initialize groups table with IDs"""
    if not args.ids:
        print("❌ Error: --ids parameter is required")
        print("Example: --ids 12345,67890,11111")
        return

    group_ids = [int(gid.strip()) for gid in args.ids.split(',')]
    print(f"📝 Initializing {len(group_ids)} groups...")

    initializer = GroupsInitializer(db)
    initializer.insert_group_ids(group_ids)


def cmd_import_groups(args):
    """Import groups from Excel file"""


    excel_file = args.file

    # Проверка существования файла
    if not Path(excel_file).exists():
        print(f"Error: File '{excel_file}' not found")
        return

    # Чтение Excel файла
    print(f"Reading {excel_file}...")
    df = pd.read_excel(excel_file)

    # Получение ID групп из первой колонки
    group_ids = df.iloc[:, 0].tolist()

    print(f"Found {len(group_ids)} group IDs")

    # Инициализация групп через GroupsInitializer
    initializer = GroupsInitializer(db)
    initializer.insert_group_ids(group_ids)


def cmd_collect_groups(args):
    """Collect groups information"""
    print("🚀 Starting groups collection...")

    group_ids = None
    if args.ids:
        group_ids = [int(gid.strip()) for gid in args.ids.split(',')]

    with GroupsParser(group_ids=group_ids) as parser:
        parser.run()

    print("✅ Groups collection completed")


def cmd_collect_members(args):
    """Collect group members"""
    print("🚀 Starting members collection...")

    # Override ratio threshold if provided via CLI
    if args.ratio:
        config.members_ratio_threshold = args.ratio
        print(f"📊 Using ratio threshold: {config.members_ratio_threshold}")

    print(f"📊 Ratio threshold: {config.members_ratio_threshold} "
          f"(collect only if group members > collected * {config.members_ratio_threshold})")

    with MembersParser() as parser:
        parser.run()

    print("✅ Members collection completed")


def cmd_collect_posts(args):
    """Collect posts from groups"""
    print("🚀 Starting posts collection from groups...")

    days = args.days if args.days else None

    with PostsParser(days_to_scrape=days) as parser:
        parser.run()

    print("✅ Posts collection completed")


def cmd_collect_user_posts(args):
    """Collect posts from user walls"""
    print("🚀 Starting posts collection from users...")

    days = args.days if args.days else None

    with UserPostsParser(days_to_scrape=days) as parser:
        parser.run()

    print("✅ User posts collection completed")


def cmd_enrich_profiles(args):
    """Enrich user profiles with full information"""
    print("🚀 Starting user profile enrichment...")

    with UsersProfileParser() as parser:
        parser.run()

    print("✅ Profile enrichment completed")


def cmd_filter_users(args):
    """Filter users by profile completeness"""
    print("🚀 Filtering users by profile quality...")

    filter_proc = UserProfileFilter()
    count = filter_proc.filter_full_profiles(
        target_table=args.table,
        hours_threshold=args.hours
    )

    print(f"✅ Filtered {count:,} users")


def cmd_check_groups(args):
    """Check group access restrictions"""
    print("🚀 Checking group access...")

    checker = GroupAccessChecker()
    closed_groups = checker.run()

    print(f"\n✅ Found {len(closed_groups)} groups with restricted access")

    if args.delete and closed_groups:
        print("\n🗑 Deleting restricted groups...")
        cleaner = GroupsCleaner()
        cleaner.delete_groups(closed_groups)


def cmd_stats(args):
    """Show database statistics"""
    stats = UserStatistics()
    stats.print_stats()

    if args.tables:
        cleaner = DatabaseCleaner()
        cleaner.print_table_sizes()


def cmd_cleanup_posts(args):
    """Delete old posts"""
    print(f"🧹 Cleaning up posts older than {args.months} months...")

    cleaner = PostsCleaner()
    result = cleaner.delete_old_posts(
        months=args.months,
        cleanup_comments=not args.keep_comments
    )

    print(f"\n✅ Cleanup completed:")
    print(f"   Posts deleted: {result['posts']:,}")
    print(f"   Comments deleted: {result['comments']:,}")


def cmd_cleanup_groups(args):
    """Delete groups"""
    cleaner = GroupsCleaner()

    if args.ids:
        group_ids = [int(gid.strip()) for gid in args.ids.split(',')]
        cleaner.delete_groups(group_ids)
    elif args.deactivated:
        cleaner.delete_deactivated_groups()
    elif args.min_members:
        cleaner.delete_empty_groups(min_members=args.min_members)
    else:
        print("❌ Error: Specify --ids, --deactivated, or --min-members")


def cmd_vacuum(args):
    """Run VACUUM ANALYZE"""
    print("🧹 Running VACUUM ANALYZE...")
    cleaner = DatabaseCleaner()
    cleaner.vacuum_analyze()
    print("✅ Database optimized")


def cmd_search_groups(args):
    """Search VK groups by keywords and verify using Gemini"""
    print("🚀 Starting VK group search with Gemini verification...")
    keywords = None
    if args.keywords:
        keywords = [kw.strip() for kw in args.keywords.split(',')]

    limit = args.limit if args.limit else 1000

    with VKGroupSearchParser(keywords=keywords, target_count=limit) as parser:
        parser.run()

    print("✅ Group search and verification completed")


def cmd_list_groups(args):
    """List recently added or updated groups"""
    limit = args.limit if args.limit else 50
    query = "SELECT id, name, screen_name, scraped_at FROM groups ORDER BY scraped_at DESC LIMIT %s;"
    try:
        rows = db.execute(query, (limit,))
        if not rows:
            print("No groups found in database.")
            return
        print(f"\n📋 Latest {len(rows)} added/updated groups:")
        print(f"{'ID':<15} | {'URL':<35} | {'Name'}")
        print("-" * 100)
        for row in rows:
            gid, name, screen_name, scraped_at = row
            url = f"https://vk.com/{screen_name or f'club{gid}'}"
            print(f"{gid:<15} | {url:<35} | {name}")
    except Exception as e:
        print(f"❌ Database error: {e}")


def cmd_check_duplicates(args):
    """Проверить базу данных на наличие дубликатов групп по ID или screen_name"""
    print("🔍 Проверка базы данных на наличие дубликатов групп...")
    
    try:
        # 1. Проверка по ID (первичный ключ)
        print("1. Проверка дубликатов по ID (PRIMARY KEY)...")
        id_dup_query = """
            SELECT id, COUNT(*) 
            FROM groups 
            GROUP BY id 
            HAVING COUNT(*) > 1;
        """
        rows = db.execute(id_dup_query)
        if rows:
            print(f"⚠️ Найдено {len(rows)} дублирующихся ID! (Нарушение целостности):")
            for row in rows:
                print(f"   ID: {row[0]}, Количество: {row[1]}")
        else:
            print("✅ Дубликатов по ID не найдено (целостность PRIMARY KEY в порядке).")
            
        # 2. Проверка по screen_name
        print("\n2. Проверка дубликатов по screen_name...")
        screen_dup_query = """
            SELECT screen_name, COUNT(*), ARRAY_AGG(id) 
            FROM groups 
            WHERE screen_name IS NOT NULL AND screen_name != '' 
            GROUP BY screen_name 
            HAVING COUNT(*) > 1;
        """
        rows = db.execute(screen_dup_query)
        if rows:
            print(f"⚠️ Найдено {len(rows)} дублирующихся screen_name:")
            for row in rows:
                print(f"   Screen Name: '{row[0]}', Количество: {row[1]}, IDs: {row[2]}")
        else:
            print("✅ Дубликатов по screen_name не найдено.")
            
        # 3. Проверка по названию (информационно)
        print("\n3. Проверка идентичных названий групп (информационно)...")
        name_dup_query = """
            SELECT name, COUNT(*), ARRAY_AGG(id) 
            FROM groups 
            WHERE name IS NOT NULL AND name != '' 
            GROUP BY name 
            HAVING COUNT(*) > 1;
        """
        rows = db.execute(name_dup_query)
        if rows:
            print(f"ℹ️ Найдено {len(rows)} названий, которые используются несколькими группами:")
            for row in rows[:10]:
                print(f"   Название: '{row[0]}', Количество: {row[1]}, IDs: {row[2][:5]}")
            if len(rows) > 10:
                print(f"   ... и еще {len(rows) - 10} групп с одинаковыми названиями.")
        else:
            print("✅ Одинаковых названий не найдено.")
            
    except Exception as e:
        print(f"❌ Ошибка базы данных при проверке: {e}")


def cmd_reset_state(args):
    """Reset parser state"""
    if args.parser == 'all':
        state_manager.clear()
        db.execute("UPDATE groups SET members_scraped_at = NULL;")
        print("✅ All parser states reset (including members collection timestamps)")
    else:
        state_manager.clear_parser_state(args.parser)
        if args.parser == 'members':
            db.execute("UPDATE groups SET members_scraped_at = NULL;")
            print("✅ Reset members collection timestamps in database")
        print(f"✅ State reset for parser: {args.parser}")


def cmd_test(args):
    """Run full test pipeline with micro-volumes"""
    print("="*60)
    print("🧪 TEST MODE - Full Pipeline Dry Run")
    print("="*60)

    # Safety check
    if config.db_schema == 'clustering_article':
        print("\n❌ ERROR: Cannot run test in PRODUCTION schema!")
        print("   Switch to test environment first:")
        print("   python tests/switch_to_test.py test")
        return

    print(f"\n✅ Test schema: {config.db_schema}")
    print(f"✅ Log file: {config.log_file}")

    # Test configuration - multiple groups for better coverage
    TEST_GROUP_IDS = [1, 174105461]  # Mix of different group sizes
    TEST_MEMBERS_LIMIT = 60  # Force pagination (3 cycles of 20)
    TEST_POSTS_LIMIT = 50  # Enough to test pagination and DB writes
    TEST_USER_POSTS_LIMIT = 10  # Per user

    print(f"\n📋 Test Plan:")
    print(f"   1. Parse {len(TEST_GROUP_IDS)} groups (IDs: {TEST_GROUP_IDS})")
    print(f"   2. Parse {TEST_MEMBERS_LIMIT} members from each group (batches of 20)")
    print(f"   3. Enrich profiles of collected users")
    print(f"   4. Parse {TEST_POSTS_LIMIT} posts from each group (batches of 20)")
    print(f"   5. Parse {TEST_USER_POSTS_LIMIT} posts from each user wall")
    print(f"\n⚠️  Small batch sizes (20) will force pagination cycles")
    print(f"⚠️  Cutoff date set to 2015 to guarantee post collection")
    print()

    try:
        # Step 1: Initialize groups
        print("\n" + "="*60)
        print("Step 1: Initializing test groups")
        print("="*60)
        initializer = GroupsInitializer(db)
        initializer.insert_group_ids(TEST_GROUP_IDS)

        # Step 2: Collect groups info
        print("\n" + "="*60)
        print("Step 2: Collecting groups information")
        print("="*60)
        with GroupsParser(group_ids=TEST_GROUP_IDS, test_limit=len(TEST_GROUP_IDS)) as parser:
            parser.run()

        # Step 3: Collect members
        print("\n" + "="*60)
        print(f"Step 3: Collecting {TEST_MEMBERS_LIMIT} members per group")
        print("="*60)
        print("⚠️  Using batch_size=20 to test pagination (expect 3+ cycles)")
        with MembersParser(test_limit=TEST_MEMBERS_LIMIT) as parser:
            parser.run()

        # Step 4: Enrich user profiles
        print("\n" + "="*60)
        print(f"Step 4: Enriching user profiles")
        print("="*60)
        with UsersProfileParser(test_limit=TEST_MEMBERS_LIMIT * len(TEST_GROUP_IDS)) as parser:
            parser.run()

        # Step 5: Collect group posts
        print("\n" + "="*60)
        print(f"Step 5: Collecting {TEST_POSTS_LIMIT} posts per group")
        print("="*60)
        print("⚠️  Using batch_size=20 to test pagination")
        print("⚠️  Cutoff date: 2015-01-01 (collect all posts)")
        with PostsParser(test_limit=TEST_POSTS_LIMIT) as parser:
            parser.run()

        # Step 6: Collect user posts
        print("\n" + "="*60)
        print(f"Step 6: Collecting {TEST_USER_POSTS_LIMIT} posts per user")
        print("="*60)
        with UserPostsParser(test_limit=TEST_USER_POSTS_LIMIT) as parser:
            parser.run()

        # Step 7: Show statistics
        print("\n" + "="*60)
        print("Step 7: Test Results")
        print("="*60)
        stats = UserStatistics()
        stats.print_stats()

        print("\n" + "="*60)
        print("✅ TEST COMPLETED SUCCESSFULLY!")
        print("="*60)
        print("\nVerify:")
        print("  ✓ Multiple pagination cycles executed")
        print("  ✓ Posts saved to database (check Saved count > 0)")
        print("  ✓ All data in test schema")
        print("\nNext steps:")
        print("  - Review logs in:", config.log_file)
        print("  - Check data: python main.py stats")
        print("  - Clean test data: python tests/clean_test_data.py")
        print("  - Return to production: python tests/switch_to_test.py production")

    except Exception as e:
        print("\n" + "="*60)
        print("❌ TEST FAILED")
        print("="*60)
        print(f"Error: {e}")
        logging.exception("Test failed")
        raise


def main():
    """Main CLI entry point"""
    parser = argparse.ArgumentParser(
        description='VK Parser - Unified data collection and processing tool',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Initialize database
  python main.py init-db

  # Collect data
  python main.py collect-groups --ids 12345,67890
  python main.py collect-members
  python main.py collect-posts --days 180
  python main.py enrich-profiles

  # Analytics
  python main.py stats
  python main.py filter-users --table best_users
  python main.py check-groups

  # Cleanup
  python main.py cleanup-posts --months 6
  python main.py cleanup-groups --deactivated
  python main.py vacuum
        """
    )

    parser.add_argument(
        '--log-level',
        default=config.log_level,
        choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'],
        help='Logging level'
    )

    parser.add_argument(
        '--test',
        action='store_true',
        help='Run full test pipeline (shortcut for test command)'
    )

    subparsers = parser.add_subparsers(dest='command', help='Available commands')

    # Database initialization
    subparsers.add_parser('init-db', help='Initialize database schema')

    # Initialize groups
    init_groups_parser = subparsers.add_parser('init-groups', help='Initialize groups table with IDs')
    init_groups_parser.add_argument('--ids', required=True, help='Comma-separated group IDs')

    # Import groups from Excel
    import_groups_parser = subparsers.add_parser('import-groups', help='Import groups from Excel file')
    import_groups_parser.add_argument('--file', default='vk_groups_to_import.xlsx', help='Excel file path')

    # Collection commands
    collect_groups_parser = subparsers.add_parser('collect-groups', help='Collect groups information')
    collect_groups_parser.add_argument('--ids', help='Comma-separated group IDs (optional)')

    collect_members_parser = subparsers.add_parser('collect-members', help='Collect group members')
    collect_members_parser.add_argument(
        '--ratio', type=float,
        help='Ratio threshold: collect only if group members > collected * ratio (default from .env)'
    )

    collect_posts_parser = subparsers.add_parser('collect-posts', help='Collect posts from groups')
    collect_posts_parser.add_argument('--days', type=int, help='Days to scrape (default from config)')

    collect_user_posts_parser = subparsers.add_parser('collect-user-posts', help='Collect posts from users')
    collect_user_posts_parser.add_argument('--days', type=int, help='Days to scrape (default from config)')

    subparsers.add_parser('enrich-profiles', help='Enrich user profiles')

    # Analytics commands
    filter_users_parser = subparsers.add_parser('filter-users', help='Filter users by profile quality')
    filter_users_parser.add_argument('--table', default='new_users', help='Target table name')
    filter_users_parser.add_argument('--hours', type=int, default=50, help='Max data age in hours')

    check_groups_parser = subparsers.add_parser('check-groups', help='Check group access restrictions')
    check_groups_parser.add_argument('--delete', action='store_true', help='Delete restricted groups')

    stats_parser = subparsers.add_parser('stats', help='Show database statistics')
    stats_parser.add_argument('--tables', action='store_true', help='Show table sizes')

    # Cleanup commands
    cleanup_posts_parser = subparsers.add_parser('cleanup-posts', help='Delete old posts')
    cleanup_posts_parser.add_argument('--months', type=int, default=6, help='Age threshold in months')
    cleanup_posts_parser.add_argument('--keep-comments', action='store_true', help='Keep orphaned comments')

    cleanup_groups_parser = subparsers.add_parser('cleanup-groups', help='Delete groups')
    cleanup_groups_parser.add_argument('--ids', help='Comma-separated group IDs')
    cleanup_groups_parser.add_argument('--deactivated', action='store_true', help='Delete deactivated groups')
    cleanup_groups_parser.add_argument('--min-members', type=int, help='Delete groups with fewer members')

    subparsers.add_parser('vacuum', help='Run VACUUM ANALYZE')

    # State management
    reset_state_parser = subparsers.add_parser('reset-state', help='Reset parser state')
    reset_state_parser.add_argument(
        'parser',
        choices=['all', 'groups', 'members', 'posts', 'user_posts', 'users_profile'],
        help='Parser to reset'
    )

    # Search groups command
    search_groups_parser = subparsers.add_parser('search-groups', help='Search and verify VK groups using Gemini')
    search_groups_parser.add_argument('--keywords', help='Comma-separated search keywords')
    search_groups_parser.add_argument('--limit', type=int, default=1000, help='Total target number of verified groups to add (default: 1000)')

    # List groups command
    list_groups_parser = subparsers.add_parser('list-groups', help='List recently added/updated groups')
    list_groups_parser.add_argument('--limit', type=int, default=50, help='Number of groups to display (default: 50)')

    # Check duplicates command
    subparsers.add_parser('check-duplicates', help='Проверить базу данных на наличие дубликатов групп')

    # Test command
    test_parser = subparsers.add_parser('test', help='Run full test pipeline with micro-volumes')
    test_parser.add_argument('--group-id', type=int, help='Test group ID (default: 1)')

    args = parser.parse_args()

    # Handle --test flag as shortcut
    if args.test and not args.command:
        args.command = 'test'
        args.group_id = None

    if not args.command:
        parser.print_help()
        return

    # Setup logging
    setup_logging(args.log_level)

    # Command routing
    commands = {
        'init-db': cmd_init_db,
        'init-groups': cmd_init_groups,
        'import-groups': cmd_import_groups,
        'collect-groups': cmd_collect_groups,
        'collect-members': cmd_collect_members,
        'collect-posts': cmd_collect_posts,
        'collect-user-posts': cmd_collect_user_posts,
        'enrich-profiles': cmd_enrich_profiles,
        'filter-users': cmd_filter_users,
        'check-groups': cmd_check_groups,
        'stats': cmd_stats,
        'cleanup-posts': cmd_cleanup_posts,
        'cleanup-groups': cmd_cleanup_groups,
        'vacuum': cmd_vacuum,
        'reset-state': cmd_reset_state,
        'test': cmd_test,
        'search-groups': cmd_search_groups,
        'list-groups': cmd_list_groups,
        'check-duplicates': cmd_check_duplicates,
    }

    try:
        start_time = datetime.now()
        print(f"\n{'='*60}")
        print(f"🚀 VK Parser - {args.command}")
        print(f"Started at: {start_time.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'='*60}\n")

        commands[args.command](args)

        end_time = datetime.now()
        duration = end_time - start_time
        print(f"\n{'='*60}")
        print(f"✅ Completed in {duration}")
        print(f"{'='*60}\n")

    except KeyboardInterrupt:
        print("\n\n🛑 Interrupted by user")
        sys.exit(1)
    except VkAPIError as e:
        if e.code == 9:
            print(f"\n\n⚠️ Сбор приостановлен: VK Flood Control (ошибка 9).")
            print("Прогресс сбора был сохранен. Пожалуйста, повторите попытку позже.")
            sys.exit(0)
        elif e.code == 29:
            print(f"\n\n⚠️ Сбор приостановлен: Достигнут лимит запросов VK (ошибка 29).")
            print("Прогресс сбора был сохранен. Пожалуйста, повторите попытку позже.")
            sys.exit(0)
        else:
            print(f"\n\n❌ VK API Error: {e}")
            logging.exception("VK API error")
            sys.exit(1)
    except Exception as e:
        print(f"\n\n❌ Error: {e}")
        logging.exception("Fatal error")
        sys.exit(1)


if __name__ == '__main__':
    main()
