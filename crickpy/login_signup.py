from __future__ import annotations

from mysql.connector import IntegrityError

from .audience import Audience
from .exceptions import InvalidEmailException, InvalidNameException, InvalidPasswordException
from .match_simulation import get_valid_choice
from .sql_query import get_con
from .tournament import organize_match, set_schedule_from_db, start_match


def get_valid_name() -> str:
    while True:
        try:
            name = " ".join(input().strip().upper().split())
            if not name:
                raise InvalidNameException("Name cannot be empty")
            if len(name) < 2:
                raise InvalidNameException("Name must have at least 2 characters")
            if len(name) > 17:
                raise InvalidNameException("Maximum 17 characters allowed")
            if not all(c.isalpha() or c == " " for c in name):
                raise InvalidNameException("Only letters and spaces are allowed")
            return name
        except InvalidNameException as e:
            print(e)
            print("Please enter again: ", end="")


def get_valid_email() -> str:
    while True:
        try:
            email = input().strip().lower()
            if not email:
                raise InvalidEmailException("Email cannot be empty")
            if not email.endswith("@gmail.com"):
                raise InvalidEmailException("Email must end with @gmail.com")
            allowed = set("abcdefghijklmnopqrstuvwxyz0123456789.@")
            if any(c not in allowed for c in email):
                raise InvalidEmailException("Email can only contain letters, numbers, dots, and @")
            return email
        except InvalidEmailException as e:
            print(e)
            print("Please enter again: ", end="")


def get_valid_password() -> str:
    specials = set("!@#$%^&()_+-=[]{};:'\".,<>/?\\|`~")
    while True:
        try:
            password = input()
            if len(password) < 8 or len(password) > 100:
                raise InvalidPasswordException("Password must be between 8 and 100 characters long")
            if not any(c.islower() for c in password):
                raise InvalidPasswordException("Password must contain at least one lowercase letter")
            if not any(c.isupper() for c in password):
                raise InvalidPasswordException("Password must contain at least one uppercase letter")
            if not any(c.isdigit() for c in password):
                raise InvalidPasswordException("Password must contain at least one digit")
            if not any(c in specials for c in password):
                raise InvalidPasswordException("Password must contain at least one special character")
            return password
        except InvalidPasswordException as e:
            print(e)
            print("Please enter again: ", end="")


def _signup() -> None:
    print("Enter Full Name: ", end="")
    full_name = get_valid_name()

    print("Enter Email ID: ", end="")
    email = get_valid_email()

    print("Enter Password: ", end="")
    password = get_valid_password()

    role = input("Enter Role (HOST / AUDIENCE): ").strip().upper()

    with get_con() as con:
        with con.cursor() as cur:
            try:
                cur.execute(
                    "INSERT INTO Users (full_name, email, password, role) VALUES (%s, %s, %s, %s)",
                    (full_name, email, password, role),
                )
                con.commit()
                print("Signup successful!")
            except IntegrityError:
                print("Email already exists. Please login.")


def _host_menu(email: str) -> None:
    while True:
        choice = get_valid_choice(
            "\nEnter 1 for new matches\nEnter 2 for saved matches\nEnter 3 for exit\nChoice: ", 1, 3
        )
        if choice == 1:
            if organize_match(email):
                start_match()
        elif choice == 2:
            set_schedule_from_db(email)
            start_match()
        else:
            break


def _login() -> None:
    email = input("Enter Email ID: ").strip().lower()
    password = input("Enter Password: ").strip()

    role = ""
    full_name = ""
    with get_con() as con:
        with con.cursor(dictionary=True) as cur:
            cur.execute("SELECT * FROM Users WHERE email = %s AND password = %s", (email, password))
            row = cur.fetchone()
            if row:
                full_name = row["full_name"]
                role = row["role"]

    if not role:
        print("Invalid credentials. Enter valid input")
        return

    print(f"Login successful! Welcome, {full_name}")
    print(f"Role: {role}")

    if role.lower() == "host":
        _host_menu(email)
    elif role.lower() == "audience":
        Audience().audience_menu()


def main() -> None:
    print("1savaliya5@gmail.com")
    print("Krish@1101")
    while True:
        choice = get_valid_choice("1. Signup \n2. Login\n3. Exit\nEnter choice: ", 1, 3)
        if choice == 1:
            _signup()
        elif choice == 2:
            _login()
        else:
            print("Thank you.")
            break
