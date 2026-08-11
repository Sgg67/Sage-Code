"""Database layer: schema setup and connection helper for the library system."""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "library.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    author TEXT NOT NULL,
    genre TEXT NOT NULL,
    is_checked_out INTEGER NOT NULL DEFAULT 0,
    checked_out_by INTEGER,
    checked_out_at TEXT,
    FOREIGN KEY (checked_out_by) REFERENCES users(id)
);
"""

SEED_BOOKS = [
    ("The Hobbit", "J.R.R. Tolkien", "Fantasy"),
    ("Dune", "Frank Herbert", "Science Fiction"),
    ("1984", "George Orwell", "Dystopian"),
    ("Pride and Prejudice", "Jane Austen", "Romance"),
    ("The Pragmatic Programmer", "Andrew Hunt", "Technology"),
    ("Clean Code", "Robert C. Martin", "Technology"),
    ("The Silent Patient", "Alex Michaelides", "Thriller"),
    ("Sapiens", "Yuval Noah Harari", "Non-Fiction"),
]


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    """Create tables if they don't exist and seed sample books on first run."""
    conn = get_connection()
    try:
        conn.executescript(SCHEMA)
        count = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
        if count == 0:
            conn.executemany(
                "INSERT INTO books (title, author, genre) VALUES (?, ?, ?)",
                SEED_BOOKS,
            )
        conn.commit()
    finally:
        conn.close()
