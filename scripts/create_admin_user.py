#!/usr/bin/env python
"""Create ONE administrator account, with a password typed by the owner.

    python scripts/create_admin_user.py <username> --database historical_data

The password is read with `getpass` (not echoed, never an argument, never
written to a file or log) and stored only as the application's own hash
(`app.auth.passwords.hash_password`). The account is given the
ADMINISTRATOR role (`sap_auth.user_role_grant`, revision 0064): it can
create users, reset passwords, deactivate users and read the log.

Data needs no grant: since revision 0063 (owner 2026-12-09) every active
user sees every published record. Further users, administrator or not, are
created from the application's Users screen.

Refuses if the username already exists, so it never overwrites anyone.
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys

import psycopg

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from app.auth.passwords import hash_password, validate_password_length

MIN_LENGTH = 12


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("username")
    ap.add_argument("--database", default="historical_data")
    ap.add_argument("--display-name", default=None)
    args = ap.parse_args()

    password = getpass.getpass(f"Password for {args.username} (min {MIN_LENGTH} chars): ")
    if len(password) < MIN_LENGTH:
        print(f"refused: password shorter than {MIN_LENGTH} characters")
        return 2
    try:
        validate_password_length(password)
    except ValueError as exc:
        print(f"refused: {exc}")
        return 2
    if getpass.getpass("Repeat password: ") != password:
        print("refused: the two entries differ")
        return 2
    password_hash = hash_password(password)
    del password

    with psycopg.connect(f"host=127.0.0.1 user=postgres dbname={args.database}") as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM sap_auth.user_account WHERE username = %s", (args.username,))
            if cur.fetchone():
                print(f"refused: user {args.username!r} already exists; nothing changed")
                return 1
            cur.execute(
                "INSERT INTO sap_auth.user_account (username, password_hash, display_name, is_active) "
                "VALUES (%s, %s, %s, true) RETURNING user_id",
                (args.username, password_hash, args.display_name or args.username),
            )
            user_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO sap_auth.user_role_grant (user_id, role) VALUES (%s, 'ADMINISTRATOR')",
                (user_id,),
            )
        conn.commit()
    print(f"created administrator {args.username} ({user_id}) in {args.database}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
