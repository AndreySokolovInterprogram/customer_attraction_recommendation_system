#!/usr/bin/env python3
"""
Helper script to switch between production and test environments
"""
import sys
import shutil
from pathlib import Path

# Реконфигурация вывода для поддержки эмодзи на Windows
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

def switch_to_test():
    """Switch to test environment"""
    script_dir = Path(__file__).parent
    env_file = script_dir.parent / 'config' / '.env'
    env_test = script_dir / '.env.test'
    env_backup = script_dir.parent / 'config' / '.env.production'

    if not env_test.exists():
        print(f"❌ .env.test file not found at {env_test}!")
        return

    # Backup current .env
    if env_file.exists():
        shutil.copy(env_file, env_backup)
        print(f"✅ Backed up current .env to {env_backup}")

    # Copy test config
    shutil.copy(env_test, env_file)
    print(f"✅ Switched to TEST environment (schema: test_clustering_article)")
    print("⚠️  Remember to switch back after testing!")

def switch_to_production():
    """Switch back to production environment"""
    script_dir = Path(__file__).parent
    env_file = script_dir.parent / 'config' / '.env'
    env_backup = script_dir.parent / 'config' / '.env.production'

    if not env_backup.exists():
        print(f"❌ .env.production backup not found at {env_backup}!")
        return

    shutil.copy(env_backup, env_file)
    print(f"✅ Switched back to PRODUCTION environment")

if __name__ == '__main__':
    import sys

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python switch_to_test.py test       - Switch to test environment")
        print("  python switch_to_test.py production - Switch to production environment")
        sys.exit(1)

    mode = sys.argv[1].lower()

    if mode == 'test':
        switch_to_test()
    elif mode in ['production', 'prod']:
        switch_to_production()
    else:
        print(f"❌ Unknown mode: {mode}")
        sys.exit(1)
