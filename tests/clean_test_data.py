#!/usr/bin/env python3
"""
Quick script to clean test data
"""
import sys
from pathlib import Path

# Реконфигурация вывода для поддержки эмодзи на Windows
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# Add parent directory to path to import core modules
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.db import db
from core.config import config

def main():
    print(f"Current schema: {config.db_schema}")

    if config.db_schema == 'clustering_article':
        print("❌ ERROR: Cannot clean production schema!")
        print("   Switch to test environment first:")
        print("   python tests/switch_to_test.py test")
        return

    print(f"\n⚠️  WARNING: This will delete ALL data in schema '{config.db_schema}'")
    response = input("Type 'yes' to confirm: ")

    if response.lower() != 'yes':
        print("❌ Cancelled")
        return

    print("\n🧹 Truncating all tables...")
    db.truncate_all_tables()
    print("✅ Test data cleaned successfully!")

if __name__ == '__main__':
    main()
