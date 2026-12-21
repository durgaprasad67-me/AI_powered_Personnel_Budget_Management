"""Promote an existing FinSight AI user to admin by exact email (case-insensitive).

Usage:
    python backend/scripts/set_admin.py <email>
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


async def promote_to_admin(email: str, user_repo: UserRepository) -> dict:
    clean_email = (email or "").strip().lower()
    if not clean_email or "@" not in clean_email:
        raise ValueError("Please provide a valid email address.")

    user = await user_repo.get_by_email(clean_email)
    if not user:
        raise LookupError(f"No user found with email: {email.strip()}")

    updated = await user_repo.update_role(str(user["id"]), "admin")
    if not updated:
        raise RuntimeError(f"Failed to update role for email: {email.strip()}")
    return updated


async def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python set_admin.py <email>")
        sys.exit(1)

    target_email = sys.argv[1].strip()
    db = get_database()
    try:
        repo = UserRepository(db[USERS])
        updated = await promote_to_admin(target_email, repo)
        print(
            f"Promoted {updated['username']} ({updated['email']}) to role='{updated['role']}'."
        )
    except (ValueError, LookupError, RuntimeError) as exc:
        print(f"Error: {exc}")
        sys.exit(1)
    finally:
        await close_database()


if __name__ == "__main__":
    asyncio.run(main())
