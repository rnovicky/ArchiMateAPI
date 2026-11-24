"""
Users and their keys (3.11.0), and the digest of a key for API_KEYS_FILE.
Works on the database of DB_URL directly, with the API running or stopped.

    python -m app.keys hash [key]                          the SHA-256 digest of a key, for the key file
    python -m app.keys users                               the users and their keys
    python -m app.keys add-user NAME ROLE [DISPLAY NAME]   a user: reader, editor or admin
    python -m app.keys add-key USER LABEL [YYYY-MM-DD]     a key for the user, shown once; expires on the date
    python -m app.keys rotate USER LABEL [YYYY-MM-DD]      a new key with the label of an old one; revoke the old
                                                           one once the new one is in use
    python -m app.keys revoke KEY_ID                       the key is refused from now on
    python -m app.keys disable USER | enable USER          all keys of the user refused, or accepted again
    python -m app.keys set-role USER ROLE
    python -m app.keys import [FILE]                       the entries of the key file (default: API_KEYS_FILE)
                                                           as users with their keys

USER is a user's name or id. On Windows: archimateapi.bat keys ...
"""

from __future__ import annotations

import datetime
import getpass
import sys

from fastapi import HTTPException

from app.auth import digest_of


def _date(text: str) -> datetime.datetime:
    return datetime.datetime.strptime(text, "%Y-%m-%d")


def _hash(args: list[str]) -> int:
    key = args[0] if args else getpass.getpass("API key: ")
    if not key:
        print("The key must not be empty.", file=sys.stderr)
        return 2
    print(digest_of(key))
    return 0


def _show_key(key, plain: str) -> None:
    print(f"Key {key.id} ({key.label}) made. It is shown only now; copy it:")
    print()
    print(f"    {plain}")
    print()
    if key.expires_at:
        print(f"It expires on {key.expires_at:%Y-%m-%d}.")


def _run(command: str, args: list[str]) -> int:
    from app.config import settings
    from app.database import SessionLocal
    from app.models.user import User
    from app.services import users

    with SessionLocal() as db:
        if command == "users":
            listed = db.query(User).order_by(User.name).all()
            if not listed:
                print("No users in the database yet (API_KEY and the key file are not listed).")
            for u in listed:
                print(f"{u.id:>4}  {u.name}  ({u.role}{', disabled' if u.disabled else ''})"
                      + (f"  {u.display_name}" if u.display_name else ""))
                for k in u.keys:
                    j = users.key_json(k)
                    print(f"        key {k.id:>4}  {k.label}  {j['state']}"
                          + (f", expires {k.expires_at:%Y-%m-%d}" if k.expires_at else "")
                          + (f", last used {k.last_used_at:%Y-%m-%d %H:%M}" if k.last_used_at else ", never used"))
            return 0
        if command == "add-user" and len(args) >= 2:
            u = users.create_user(db, args[0], args[1], " ".join(args[2:]) or None)
            print(f"User {u.id} '{u.name}' ({u.role}) made. Give them a key: add-key {u.name} <label>")
            return 0
        if command in ("add-key", "rotate") and len(args) in (2, 3):
            user = users.find_user(db, args[0])
            old = [k for k in user.keys if k.label == args[1] and k.revoked_at is None]
            if command == "rotate" and not old:
                print(f"{user.name} has no key labelled '{args[1]}'; use add-key.", file=sys.stderr)
                return 2
            key, plain = users.add_key(db, user, args[1], _date(args[2]) if len(args) == 3 else None)
            _show_key(key, plain)
            if old:
                print("Once the new key is in use, revoke the old one: "
                      + ", ".join(f"revoke {k.id}" for k in old))
            return 0
        if command == "revoke" and len(args) == 1 and args[0].isdigit():
            key = users.revoke_key(db, int(args[0]))
            print(f"Key {key.id} ({key.label}) of {key.user.name} is revoked.")
            return 0
        if command in ("disable", "enable") and len(args) == 1:
            u = users.update_user(db, users.find_user(db, args[0]), disabled=command == "disable")
            print(f"{u.name} is {'disabled' if u.disabled else 'enabled'}.")
            return 0
        if command == "set-role" and len(args) == 2:
            u = users.update_user(db, users.find_user(db, args[0]), role=args[1])
            print(f"{u.name} has the role {u.role} now.")
            return 0
        if command == "import" and len(args) <= 1:
            path = args[0] if args else settings.api_keys_file
            if not path:
                print("No file given, and API_KEYS_FILE is not set.", file=sys.stderr)
                return 2
            for line in users.import_key_file(db, path):
                print(line)
            print("The key file goes on working; remove the imported entries from it when you like.")
            return 0
    print(__doc__.strip(), file=sys.stderr)
    return 2


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("help", "-h", "--help"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    if argv[0] == "hash":
        if len(argv) > 2:
            print(__doc__.strip(), file=sys.stderr)
            return 2
        return _hash(argv[1:])
    try:
        return _run(argv[0], argv[1:])
    except HTTPException as e:
        print(e.detail, file=sys.stderr)
        return 1
    except ValueError as e:
        print(f"{e} (a date is YYYY-MM-DD)", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
