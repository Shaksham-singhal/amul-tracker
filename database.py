"""
SQLite database layer for Amul Protein Tracker.
Single file — tracker.db — stored alongside the scripts.
"""

import sqlite3
import os
from pathlib import Path

DB_PATH = Path(__file__).parent / "tracker.db"


class Database:
    def __init__(self):
        self.conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._create_tables()

    def _create_tables(self):
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                chat_id  INTEGER PRIMARY KEY,
                name     TEXT,
                email    TEXT,
                pincode  TEXT,
                created  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS products (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       TEXT NOT NULL,
                url        TEXT NOT NULL UNIQUE,
                price      TEXT,
                in_stock   INTEGER DEFAULT 0,
                last_check TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS watchlist (
                chat_id    INTEGER,
                product_id INTEGER,
                notified   INTEGER DEFAULT 0,
                PRIMARY KEY (chat_id, product_id),
                FOREIGN KEY (chat_id)    REFERENCES users(chat_id),
                FOREIGN KEY (product_id) REFERENCES products(id)
            );
        """)
        self.conn.commit()

    # ── Users ──────────────────────────────────────────────────────────────────
    def upsert_user(self, chat_id: int, name: str):
        self.conn.execute(
            "INSERT INTO users (chat_id, name) VALUES (?, ?) "
            "ON CONFLICT(chat_id) DO UPDATE SET name=excluded.name",
            (chat_id, name)
        )
        self.conn.commit()

    def get_user(self, chat_id: int):
        row = self.conn.execute(
            "SELECT * FROM users WHERE chat_id = ?", (chat_id,)
        ).fetchone()
        return dict(row) if row else None

    def set_email(self, chat_id: int, email: str):
        self.conn.execute(
            "UPDATE users SET email = ? WHERE chat_id = ?", (email, chat_id)
        )
        self.conn.commit()

    def set_pincode(self, chat_id: int, pincode: str):
        self.conn.execute(
            "UPDATE users SET pincode = ? WHERE chat_id = ?", (pincode, chat_id)
        )
        self.conn.commit()

    def get_all_users(self):
        rows = self.conn.execute("SELECT * FROM users").fetchall()
        return [dict(r) for r in rows]

    # ── Products ───────────────────────────────────────────────────────────────
    def upsert_product(self, name: str, url: str, price: str, in_stock: bool) -> int:
        """Insert or update a product; returns its id."""
        self.conn.execute(
            """
            INSERT INTO products (name, url, price, in_stock, last_check)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(url) DO UPDATE SET
                name       = excluded.name,
                price      = excluded.price,
                in_stock   = excluded.in_stock,
                last_check = CURRENT_TIMESTAMP
            """,
            (name, url, price, int(in_stock))
        )
        self.conn.commit()
        row = self.conn.execute("SELECT id FROM products WHERE url = ?", (url,)).fetchone()
        return row["id"]

    def get_all_products(self):
        rows = self.conn.execute(
            "SELECT * FROM products ORDER BY name"
        ).fetchall()
        return [dict(r) for r in rows]

    def get_product(self, product_id: int):
        row = self.conn.execute(
            "SELECT * FROM products WHERE id = ?", (product_id,)
        ).fetchone()
        return dict(row) if row else None

    def get_product_prev_status(self, url: str) -> bool | None:
        """Returns the in_stock status before the current scrape, or None if new."""
        row = self.conn.execute(
            "SELECT in_stock FROM products WHERE url = ?", (url,)
        ).fetchone()
        return bool(row["in_stock"]) if row else None

    # ── Watchlist ──────────────────────────────────────────────────────────────
    def add_to_watchlist(self, chat_id: int, product_id: int):
        self.conn.execute(
            "INSERT OR IGNORE INTO watchlist (chat_id, product_id) VALUES (?, ?)",
            (chat_id, product_id)
        )
        self.conn.commit()

    def remove_from_watchlist(self, chat_id: int, product_id: int):
        self.conn.execute(
            "DELETE FROM watchlist WHERE chat_id = ? AND product_id = ?",
            (chat_id, product_id)
        )
        self.conn.commit()

    def get_user_watchlist_ids(self, chat_id: int) -> set:
        rows = self.conn.execute(
            "SELECT product_id FROM watchlist WHERE chat_id = ?", (chat_id,)
        ).fetchall()
        return {r["product_id"] for r in rows}

    def get_user_watchlist(self, chat_id: int):
        rows = self.conn.execute(
            """
            SELECT p.id, p.name, p.price, p.in_stock, p.url
            FROM watchlist w
            JOIN products p ON p.id = w.product_id
            WHERE w.chat_id = ?
            ORDER BY p.name
            """,
            (chat_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    def get_watchers_for_product(self, product_id: int):
        """Returns all users watching a given product."""
        rows = self.conn.execute(
            """
            SELECT u.chat_id, u.name, u.email
            FROM watchlist w
            JOIN users u ON u.chat_id = w.chat_id
            WHERE w.product_id = ?
            """,
            (product_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    def close(self):
        self.conn.close()
