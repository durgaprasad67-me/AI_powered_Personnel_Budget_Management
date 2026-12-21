import asyncio
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Add backend directory to sys.path
backend_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(backend_dir))

# Isolate verification writes to a dedicated test database — never touch production finsight_db.
TEST_DB_NAME = os.environ.setdefault("TEST_DATABASE_NAME", "finsight_test_db")
if TEST_DB_NAME == "finsight_db":
    raise RuntimeError("Refusing to run verify_step2_db.py against finsight_db.")
os.environ["DATABASE_NAME"] = TEST_DB_NAME

from pymongo.errors import DuplicateKeyError

from app.api.v1.endpoints.auth import delete_user_and_data
from app.core.config import get_settings
from app.core.security import hash_password, hash_token, verify_password
from app.db.client import close_database, get_database
from app.db.collections import (
    FINANCIAL_GOALS,
    SESSIONS,
    USERS,
)
from app.db.indexes import ensure_indexes
from app.repositories.goals import GoalRepository
from app.repositories.sessions import SessionRepository
from app.repositories.users import UserRepository
from scripts.migrate_add_user_id import run_migration


async def verify_step2():
    print("==================================================")
    print(" STEP 2 DATABASE VERIFICATION SUITE")
    print("==================================================")

    get_settings.cache_clear()
    db = get_database()
    if db.name == "finsight_db":
        raise RuntimeError("Safety abort: refusing to write test data to finsight_db.")
    await db.command("ping")
    print(f"[1/6] MongoDB ping successful (isolated test DB: {db.name}).")

    user_repo = UserRepository(db[USERS])
    session_repo = SessionRepository(db[SESSIONS])
    goal_repo = GoalRepository(db[FINANCIAL_GOALS])
    unique_suffix = uuid.uuid4().hex[:8]
    user_id: str | None = None
    user_a = f"user_a_{unique_suffix}"
    user_b = f"user_b_{unique_suffix}"

    try:
        # 1. Ensure indexes
        await ensure_indexes(db)
        print("[2/6] Collections & indexes created successfully.")

        # 2. Verify Users collection & Argon2id password hashing
        test_email = f"test_{unique_suffix}@example.com"
        test_username = f"user_{unique_suffix}"
        plain_pass = "SecureP@ssw0rd!2026"
        pwd_hash = hash_password(plain_pass)

        assert pwd_hash.startswith("$argon2id$"), "Password hash is not Argon2id"
        assert verify_password(plain_pass, pwd_hash), "Password verification failed"
        assert not verify_password("WrongPassword!", pwd_hash), (
            "Password verification false-positive"
        )

        created_user = await user_repo.create(
            {
                "email": test_email,
                "username": test_username,
                "password_hash": pwd_hash,
            }
        )
        user_id = created_user["id"]
        assert created_user["email"] == test_email.lower()
        assert created_user["username"] == test_username
        assert created_user["failed_login_attempts"] == 0
        assert created_user["lockout_until"] is None
        assert created_user["is_active"] is True
        print(f"[3/6] User created with Argon2id hash & required fields: ID={user_id}")

        # Verify unique email index
        try:
            await user_repo.create(
                {
                    "email": test_email,
                    "username": f"other_{unique_suffix}",
                    "password_hash": pwd_hash,
                }
            )
            assert False, "Duplicate email did not raise DuplicateKeyError"
        except DuplicateKeyError:
            print("  - Unique email index confirmed.")

        # Verify unique username index
        try:
            await user_repo.create(
                {
                    "email": f"unique_{unique_suffix}@example.com",
                    "username": test_username,
                    "password_hash": pwd_hash,
                }
            )
            assert False, "Duplicate username did not raise DuplicateKeyError"
        except DuplicateKeyError:
            print("  - Unique username index confirmed.")

        # Verify lookup by identifier
        found_by_email = await user_repo.get_by_identifier(test_email)
        assert found_by_email and found_by_email["id"] == user_id
        found_by_username = await user_repo.get_by_identifier(test_username)
        assert found_by_username and found_by_username["id"] == user_id
        print("  - Lookup by email and username confirmed.")

        # 3. Verify Sessions collection & TTL index
        raw_token = f"raw_refresh_token_{unique_suffix}"
        token_hash = hash_token(raw_token)
        expires_at = datetime.now(timezone.utc) + timedelta(days=7)

        session = await session_repo.create_session(
            user_id=user_id,
            refresh_token_hash=token_hash,
            expires_at=expires_at,
            user_agent="FinSight-TestClient/1.0",
            ip_address="127.0.0.1",
        )
        session_id = session["id"]
        assert session["user_id"] == user_id
        assert session["refresh_token_hash"] == token_hash
        assert session["revoked"] is False
        assert session["user_agent"] == "FinSight-TestClient/1.0"

        # Verify lookup
        found_sess = await session_repo.get_by_token_hash(token_hash)
        assert found_sess and found_sess["id"] == session_id

        # Verify revoke
        revoked = await session_repo.revoke_session(session_id)
        assert revoked is True
        found_revoked = await session_repo.get_by_token_hash(token_hash)
        assert found_revoked and found_revoked["revoked"] is True

        # Check TTL index existence on sessions
        session_indexes = await db[SESSIONS].index_information()
        assert "sessions_expires_at_ttl" in session_indexes
        assert session_indexes["sessions_expires_at_ttl"].get("expireAfterSeconds") == 0
        print(
            "[4/6] Sessions created, verified, and TTL index (expireAfterSeconds=0) confirmed."
        )

        # 4. Verify User Scoping on Financial Goals
        goal_a = await goal_repo.create(
            {
                "name": "Vacation Fund",
                "target_amount": 5000.0,
                "current_amount": 1000.0,
                "status": "active",
            },
            user_id=user_a,
        )
        goal_b = await goal_repo.create(
            {
                "name": "Emergency Fund",
                "target_amount": 10000.0,
                "current_amount": 2500.0,
                "status": "active",
            },
            user_id=user_b,
        )

        items_a, total_a = await goal_repo.list({}, user_id=user_a, limit=10, skip=0)
        assert any(g["id"] == goal_a["id"] for g in items_a)
        assert not any(g["id"] == goal_b["id"] for g in items_a)

        items_b, total_b = await goal_repo.list({}, user_id=user_b, limit=10, skip=0)
        assert any(g["id"] == goal_b["id"] for g in items_b)
        assert not any(g["id"] == goal_a["id"] for g in items_b)

        assert await goal_repo.get(goal_b["id"], user_id=user_a) is None
        assert await goal_repo.get(goal_a["id"], user_id=user_b) is None

        updated_forbidden = await goal_repo.update(
            goal_b["id"], {"name": "Hacked"}, user_id=user_a
        )
        assert updated_forbidden is None
        print(
            "[5/6] Multi-user data isolation on Goals verified (User A cannot view/edit User B)."
        )

        # 5. Verify Migration Script (Dry-Run and Apply)
        dry_run_report = await run_migration(apply=False)
        assert "collections" in dry_run_report

        apply_report = await run_migration(apply=True)
        assert "collections" in apply_report
        print("[6/6] Migration script verified with both --dry-run and --apply modes.")

        print("\nALL STEP 2 DATABASE CHECKS PASSED SUCCESSFULLY!\n")
    finally:
        # Always clean up synthetic records even if an assertion fails.
        await db[FINANCIAL_GOALS].delete_many({"user_id": {"$in": [user_a, user_b]}})
        if user_id:
            await delete_user_and_data(user_id, db, user_repo, session_repo)
        await close_database()


if __name__ == "__main__":
    asyncio.run(verify_step2())
