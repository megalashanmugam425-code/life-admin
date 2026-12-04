"""
database.py — SQLite connection and schema setup.

This file is the single source of truth for the database.
Call `init_db()` once at app startup to ensure the tables exist.
"""

import sqlite3
import os

# Store the database file in the project root
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "tasks.db")


def get_connection() -> sqlite3.Connection:
    """Return a SQLite connection with row_factory so rows behave like dicts."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # lets us access columns by name
    conn.execute("PRAGMA journal_mode=WAL")  # safer for concurrent reads
    return conn


def init_db() -> None:
    """Create all tables if they don't already exist."""
    conn = get_connection()
    cursor = conn.cursor()

    # Main tasks table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            title       TEXT    NOT NULL,
            description TEXT    DEFAULT '',
            deadline    TEXT,           -- ISO 8601 string: YYYY-MM-DD HH:MM:SS
            duration    REAL    DEFAULT 1.0,  -- estimated hours
            priority    TEXT    DEFAULT 'medium',  -- high / medium / low
            status      TEXT    DEFAULT 'pending', -- pending / completed / overdue
            created_at  TEXT    DEFAULT (datetime('now')),
            updated_at  TEXT    DEFAULT (datetime('now'))
        )
    """)

    # Schedule table — stores the generated daily schedule blocks
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS schedule (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id     INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            date        TEXT    NOT NULL,  -- YYYY-MM-DD
            start_time  TEXT    NOT NULL,  -- HH:MM
            end_time    TEXT    NOT NULL,  -- HH:MM
            created_at  TEXT    DEFAULT (datetime('now'))
        )
    """)

    conn.commit()
    conn.close()
