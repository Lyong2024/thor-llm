#!/usr/bin/env python3
"""Reset a thor-llm user's password from the server shell.

Usage:
    python3 backend/scripts/reset_password.py [username] [new_password]

If new_password is omitted, it is prompted twice without echo. Existing login
sessions for that user are invalidated. API keys are left untouched.
"""

from __future__ import annotations

import getpass
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import auth
import db


def main() -> int:
    username = sys.argv[1].strip() if len(sys.argv) > 1 else input("Username: ").strip()
    if not username:
        print("username required", file=sys.stderr)
        return 2

    if len(sys.argv) > 2:
        password = sys.argv[2]
    else:
        password = getpass.getpass("New password (at least 8 characters): ")
        confirm = getpass.getpass("Confirm new password: ")
        if password != confirm:
            print("passwords do not match", file=sys.stderr)
            return 2
    if len(password) < 8:
        print("password must be at least 8 characters", file=sys.stderr)
        return 2

    db.init()
    row = db.one("SELECT id FROM users WHERE username = ?", (username,))
    if row is None:
        print(f"user not found: {username}", file=sys.stderr)
        return 1
    new_hash = auth.hash_password(password)

    def op(conn) -> None:
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, row["id"]))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["id"],))

    db.write(op)
    print(f"password updated for {username}; existing sessions cleared")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
