import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import psycopg2
from core.config import Config

cfg = Config()
print(f"Connecting to {cfg.db_host}:{cfg.db_port}/{cfg.db_name} as {cfg.db_user}...")

try:
    conn = psycopg2.connect(
        host=cfg.db_host,
        port=cfg.db_port,
        user=cfg.db_user,
        password=cfg.db_password,
        dbname=cfg.db_name,
        connect_timeout=5,
        options=f"-c search_path={cfg.db_schema}"
    )
    cur = conn.cursor()
    cur.execute("SELECT version()")
    print(f"PostgreSQL: {cur.fetchone()[0][:80]}")
    cur.execute("SELECT current_database(), current_user")
    db, user = cur.fetchone()
    print(f"Database: {db}, User: {user}")
    conn.close()
    print("Connection OK!")
except Exception as e:
    print(f"Connection failed: {e}")
