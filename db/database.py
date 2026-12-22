import os
import sys
import sqlite3
from pathlib import Path

from flask import g, current_app


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(
            current_app.config['DATABASE_PATH'],
            detect_types=sqlite3.PARSE_DECLTYPES,
        )
        g.db.row_factory = sqlite3.Row
        g.db.execute('PRAGMA foreign_keys = ON')
        g.db.execute('PRAGMA journal_mode = WAL')
    return g.db


def close_db(e=None):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    # When frozen, schema.sql is bundled inside _MEIPASS
    if getattr(sys, 'frozen', False):
        schema_path = os.path.join(sys._MEIPASS, 'db', 'schema.sql')
    else:
        schema_path = Path(__file__).parent / 'schema.sql'
    with open(schema_path, 'r') as f:
        db.executescript(f.read())


def migrate_db():
    """Apply incremental schema migrations for existing databases."""
    db = get_db()
    columns = [row[1] for row in db.execute('PRAGMA table_info(scan_hosts)').fetchall()]
    if 'is_new_device' not in columns:
        db.execute('ALTER TABLE scan_hosts ADD COLUMN is_new_device INTEGER DEFAULT 0')
    if 'open_ports' not in columns:
        db.execute("ALTER TABLE scan_hosts ADD COLUMN open_ports TEXT DEFAULT ''")
    if 'discovered_services' not in columns:
        db.execute("ALTER TABLE scan_hosts ADD COLUMN discovered_services TEXT DEFAULT ''")
    if 'device_class' not in columns:
        db.execute('ALTER TABLE scan_hosts ADD COLUMN device_class TEXT')
    db.commit()


def get_standalone_db(db_path):
    """Create a standalone connection for background threads (not tied to Flask request)."""
    conn = sqlite3.connect(db_path, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    conn.execute('PRAGMA journal_mode = WAL')
    return conn
