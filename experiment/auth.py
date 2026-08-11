"""User authentication: registration and login with bcrypt password hashing."""

import getpass
import re
import sqlite3

import bcrypt

from db import get_connection

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,32}$")
MIN_PASSWORD_LENGTH = 8


def _hash_password(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _verify_password(plain_password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))


def register() -> None:
    print("\n--- Register ---")
    username = input("Choose a username: ").strip()
    if not USERNAME_RE.match(username):
        print("Username must be 3-32 characters: letters, numbers, underscores only.")
        return

    password = getpass.getpass("Choose a password (min 8 chars): ")
    if len(password) < MIN_PASSWORD_LENGTH:
        print(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
        return

    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("Passwords do not match.")
        return

    password_hash = _hash_password(password)

    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, password_hash),
        )
        conn.commit()
        print(f"Account '{username}' created. You can now log in.")
    except sqlite3.IntegrityError:
        print("That username is already taken.")
    finally:
        conn.close()


def login() -> dict | None:
    """Prompt for credentials. Returns a dict with user id/username on success, else None."""
    print("\n--- Login ---")
    username = input("Username: ").strip()
    password = getpass.getpass("Password: ")

    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, username, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    finally:
        conn.close()

    if row is None or not _verify_password(password, row["password_hash"]):
        print("Invalid username or password.")
        return None

    print(f"Welcome, {row['username']}!")
    return {"id": row["id"], "username": row["username"]}
