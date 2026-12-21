"""Promote or demote a FinSight AI user account role directly in MongoDB.

Usage:
    python scripts/set_user_role.py <email_or_username> <admin|user>
"""

import asyncio
import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.db.client import close_database, get_database
from app.db.collections import USERS
from app.repositories.users import UserRepository


async def main() -> None:
    if len(sys.argv) != 3 or sys.argv[2] not in ("admin", "user"):
        print("Usage: python scripts/set_user_role.py <email_or_username> <admin|user>")
        sys.exit(1)

    identifier = sys.argv[1].strip()
    role = sys.argv[2]

    db = get_database()
    try:
        repo = UserRepository(db[USERS])
        user = await repo.get_by_identifier(identifier)
        if not user:
            print(f"User not found: {identifier}")
            sys.exit(1)

        updated = await repo.update_role(str(user["id"]), role)
        print(
            f"Updated {updated['username']} ({updated['email']}) role: "
            f"{user.get('role', 'user')} -> {updated['role']}"
        )
    finally:
        await close_database()


if __name__ == "__main__":
    asyncio.run(main())
