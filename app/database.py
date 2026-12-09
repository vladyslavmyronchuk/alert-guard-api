"""
Модуль підключення та ініціалізації локальної бази даних SQLite.
Містить таблиці для API-ключів, списку об'єктів моніторингу та журналу аудиту запитів.
"""

import os
import sqlite3
from datetime import datetime, timezone

DB_PATH = os.getenv("DB_PATH", "alert_guard.db")


def get_db_connection() -> sqlite3.Connection:
    """Відкриває з'єднання з SQLite та налаштовує повернення рядків у вигляді словників (sqlite3.Row)."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Створює необхідні таблиці у БД (якщо вони ще не існують) та додає початкові API-ключі."""
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1. Таблиця ключів доступу до нашого API
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS api_keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key_value TEXT UNIQUE NOT NULL,
            owner_name TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
    """)

    # 2. Таблиця об'єктів моніторингу (для CRUD-ендпоінтів)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS watchlist (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            region_id TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'medium',
            note TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
    """)

    # 3. Таблиця журналу запитів (логування звернень для аудиту)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS request_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            api_key_owner TEXT NOT NULL,
            method TEXT NOT NULL,
            endpoint TEXT NOT NULL,
            status_code INTEGER NOT NULL,
            timestamp TEXT NOT NULL
        )
    """)

    # Початкові ключі доступу (ідемпотентне додавання через INSERT OR IGNORE)
    now = datetime.now(timezone.utc).isoformat()
    seed_keys = [
        ("ag-vladyslav-key-2026", "Vladyslav Myronchuk", 1, now),
        ("ag-reviewer-key-2026", "Coursework Reviewer", 1, now),
    ]
    cursor.executemany(
        """
        INSERT OR IGNORE INTO api_keys (key_value, owner_name, is_active, created_at)
        VALUES (?, ?, ?, ?)
        """,
        seed_keys,
    )

    conn.commit()
    conn.close()