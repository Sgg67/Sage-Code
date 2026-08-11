"""Book catalog operations: search, checkout, and check-in."""

from db import get_connection


def _print_books(rows) -> None:
    if not rows:
        print("No books found.")
        return
    print(f"\n{'ID':<4}{'Title':<32}{'Author':<24}{'Genre':<16}{'Status':<10}")
    print("-" * 86)
    for row in rows:
        status = "Checked out" if row["is_checked_out"] else "Available"
        print(
            f"{row['id']:<4}{row['title']:<32}{row['author']:<24}{row['genre']:<16}{status:<10}"
        )


def search_books() -> None:
    print("\n--- Search Books ---")
    print("1. By title\n2. By author\n3. By genre\n4. Show all")
    choice = input("Choose a search type: ").strip()

    field_map = {"1": "title", "2": "author", "3": "genre"}
    conn = get_connection()
    try:
        if choice in field_map:
            field = field_map[choice]
            term = input(f"Enter {field}: ").strip()
            rows = conn.execute(
                f"SELECT * FROM books WHERE {field} LIKE ? ORDER BY title",
                (f"%{term}%",),
            ).fetchall()
        elif choice == "4":
            rows = conn.execute("SELECT * FROM books ORDER BY title").fetchall()
        else:
            print("Invalid choice.")
            return
    finally:
        conn.close()

    _print_books(rows)


def checkout_book(user: dict) -> None:
    print("\n--- Checkout Book ---")
    search_books()
    book_id = input("Enter the ID of the book to check out: ").strip()
    if not book_id.isdigit():
        print("Invalid book ID.")
        return

    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
        if row is None:
            print("Book not found.")
            return
        if row["is_checked_out"]:
            print(f"'{row['title']}' is already checked out.")
            return

        conn.execute(
            """UPDATE books
               SET is_checked_out = 1, checked_out_by = ?, checked_out_at = datetime('now')
               WHERE id = ?""",
            (user["id"], book_id),
        )
        conn.commit()
        print(f"You checked out '{row['title']}'. Enjoy!")
    finally:
        conn.close()


def checkin_book(user: dict) -> None:
    print("\n--- Check In Book ---")
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM books WHERE is_checked_out = 1 AND checked_out_by = ? ORDER BY title",
            (user["id"],),
        ).fetchall()
        if not rows:
            print("You have no books checked out.")
            return

        _print_books(rows)
        book_id = input("Enter the ID of the book to check in: ").strip()
        if not book_id.isdigit():
            print("Invalid book ID.")
            return

        row = conn.execute(
            "SELECT * FROM books WHERE id = ? AND checked_out_by = ?",
            (book_id, user["id"]),
        ).fetchone()
        if row is None:
            print("That book isn't checked out under your account.")
            return

        conn.execute(
            """UPDATE books
               SET is_checked_out = 0, checked_out_by = NULL, checked_out_at = NULL
               WHERE id = ?""",
            (book_id,),
        )
        conn.commit()
        print(f"You checked in '{row['title']}'. Thanks!")
    finally:
        conn.close()


def my_books(user: dict) -> None:
    print("\n--- My Checked-Out Books ---")
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM books WHERE is_checked_out = 1 AND checked_out_by = ? ORDER BY title",
            (user["id"],),
        ).fetchall()
    finally:
        conn.close()
    _print_books(rows)
