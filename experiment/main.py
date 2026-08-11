"""Terminal library system: authenticate, then search/checkout/check-in books."""

from auth import login, register
from db import init_db
from library import checkin_book, checkout_book, my_books, search_books


def auth_menu() -> dict | None:
    while True:
        print("\n=== Library System ===")
        print("1. Login\n2. Register\n3. Quit")
        choice = input("Choose an option: ").strip()

        if choice == "1":
            user = login()
            if user:
                return user
        elif choice == "2":
            register()
        elif choice == "3":
            return None
        else:
            print("Invalid choice.")


def main_menu(user: dict) -> None:
    while True:
        print(f"\n=== Library System (logged in as {user['username']}) ===")
        print("1. Search books")
        print("2. Check out a book")
        print("3. Check in a book")
        print("4. My checked-out books")
        print("5. Log out")
        choice = input("Choose an option: ").strip()

        if choice == "1":
            search_books()
        elif choice == "2":
            checkout_book(user)
        elif choice == "3":
            checkin_book(user)
        elif choice == "4":
            my_books(user)
        elif choice == "5":
            print("Logged out.")
            return
        else:
            print("Invalid choice.")


def main() -> None:
    init_db()
    print("Welcome to the terminal Library System.")
    while True:
        user = auth_menu()
        if user is None:
            print("Goodbye!")
            break
        main_menu(user)


if __name__ == "__main__":
    main()
