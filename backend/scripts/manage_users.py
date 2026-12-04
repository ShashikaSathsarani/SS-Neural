"""Manage SS Neural user accounts from the command line.

Run from the backend folder with the backend's venv Python (DATABASE_URL in
backend/.env). Passwords are typed at a hidden prompt, never on the command
line (so they don't end up in your shell history).

    python scripts\\manage_users.py add  you@example.com "Your Name"
    python scripts\\manage_users.py passwd you@example.com      # reset password
    python scripts\\manage_users.py disable you@example.com     # block login
    python scripts\\manage_users.py enable  you@example.com
    python scripts\\manage_users.py list

Resetting a password or disabling an account also signs that user out
everywhere (their existing login cookies stop working).
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from fastapi import HTTPException  # noqa: E402

from app.services import auth, user_store  # noqa: E402


def _ask_password() -> str:
    while True:
        pw = getpass.getpass("New password: ")
        try:
            auth.validate_new_password(pw)
        except HTTPException as exc:
            print(f"  {exc.detail}")
            continue
        if getpass.getpass("Repeat password: ") != pw:
            print("  Passwords don't match, try again.")
            continue
        return pw


def _fail(msg: str) -> int:
    print(msg)
    return 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Manage SS Neural user accounts.")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="create a user")
    a.add_argument("email")
    a.add_argument("name", help='display name, e.g. "Kasun"')
    for name in ("passwd", "disable", "enable"):
        sub.add_parser(name).add_argument("email")
    sub.add_parser("list", help="list users")
    args = p.parse_args(argv)

    try:
        user_store.init_db()
    except RuntimeError as exc:   # database not reachable: show the reason only
        return _fail(str(exc))

    try:
        if args.cmd == "add":
            email = auth.validate_email(args.email)
            name = auth.validate_display_name(args.name)
            user = user_store.create_user(email, name, auth.hash_password(_ask_password()))
            if user is None:
                return _fail(f"{email} already exists. Use 'passwd' to reset the password.")
            print(f"Created user #{user.id}: {user.email} ({user.display_name})")
        elif args.cmd == "passwd":
            if user_store.get_by_email(args.email) is None:
                return _fail(f"No user with email {args.email}")
            user_store.set_password_hash(args.email, auth.hash_password(_ask_password()))
            print("Password changed. Existing sessions for this user are signed out.")
        elif args.cmd in ("disable", "enable"):
            if not user_store.set_active(args.email, args.cmd == "enable"):
                return _fail(f"No user with email {args.email}")
            print(f"User {args.cmd}d." + (" Signed out everywhere." if args.cmd == "disable" else ""))
        elif args.cmd == "list":
            users = user_store.list_users()
            if not users:
                print("No users yet.")
            for u in users:
                state = "active" if u.is_active else "DISABLED"
                last = u.last_login_at.strftime("%Y-%m-%d %H:%M") if u.last_login_at else "never"
                print(f"#{u.id:<3} {u.email:<32} {u.display_name:<20} {state:<9} last login: {last}")
    except HTTPException as exc:   # validation messages from auth.validate_*
        return _fail(str(exc.detail))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
