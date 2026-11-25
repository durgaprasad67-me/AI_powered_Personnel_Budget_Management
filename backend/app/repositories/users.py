from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.collection import AsyncCollection


def serialize_user(document: dict[str, Any]) -> dict[str, Any]:
    result = dict(document)
    result["id"] = str(result.pop("_id"))
    return result


class UserRepository:
    def __init__(self, collection: AsyncCollection):
        self.collection = collection

    @staticmethod
    def parse_id(user_id: str) -> ObjectId | None:
        if not ObjectId.is_valid(user_id):
            return None
        return ObjectId(user_id)

    async def create(self, user_data: dict[str, Any]) -> dict[str, Any]:
        doc = dict(user_data)
        now = datetime.now(timezone.utc)
        doc.setdefault("created_at", now)
        doc.setdefault("updated_at", now)
        doc.setdefault("failed_login_attempts", 0)
        doc.setdefault("locked_until", None)
        doc.setdefault("lockout_until", None)
        doc.setdefault("last_login_at", None)
        doc.setdefault("is_active", True)
        username = doc["username"].strip()
        doc["username"] = username
        doc["username_lower"] = username.lower()
        doc["email"] = doc["email"].strip().lower()

        from app.core.user_context import is_primary_user, register_primary_user_id
        is_primary = is_primary_user(doc)
        doc.setdefault("is_primary", is_primary)
        doc.setdefault("has_default_access", is_primary)

        result = await self.collection.insert_one(doc)
        saved = await self.collection.find_one({"_id": result.inserted_id})
        user = serialize_user(saved)
        if user.get("is_primary"):
            register_primary_user_id(user["id"])
        return user

    async def get_by_id(self, user_id: str) -> dict[str, Any] | None:
        object_id = self.parse_id(user_id)
        if object_id is None:
            return None
        doc = await self.collection.find_one({"_id": object_id})
        if not doc:
            return None
        user = serialize_user(doc)
        from app.core.user_context import is_primary_user, register_primary_user_id
        if is_primary_user(user):
            register_primary_user_id(user["id"])
        return user

    async def get_by_email(self, email: str) -> dict[str, Any] | None:
        norm_email = email.strip().lower()
        doc = await self.collection.find_one({"email": norm_email})
        return serialize_user(doc) if doc else None

    async def get_by_username(self, username: str) -> dict[str, Any] | None:
        norm_username = username.strip().lower()
        doc = await self.collection.find_one({"username_lower": norm_username})
        return serialize_user(doc) if doc else None

    async def get_by_identifier(self, identifier: str) -> dict[str, Any] | None:
        clean = identifier.strip()
        if "@" in clean:
            user = await self.get_by_email(clean)
            if user:
                return user
        return await self.get_by_username(clean)

    async def record_login_success(self, user_id: str) -> None:
        object_id = self.parse_id(user_id)
        if not object_id:
            return
        now = datetime.now(timezone.utc)
        await self.collection.update_one(
            {"_id": object_id},
            {
                "$set": {
                    "last_login_at": now,
                    "failed_login_attempts": 0,
                    "locked_until": None,
                    "lockout_until": None,
                    "updated_at": now,
                }
            },
        )

    async def record_login_failure(
        self,
        user_id: str,
        max_attempts: int = 5,
        lockout_minutes: int = 15,
    ) -> dict[str, Any]:
        object_id = self.parse_id(user_id)
        if not object_id:
            return {"failed_attempts": 0, "locked": False, "locked_until": None, "lockout_until": None, "remaining_attempts": max_attempts}

        user = await self.collection.find_one({"_id": object_id})
        if not user:
            return {"failed_attempts": 0, "locked": False, "locked_until": None, "lockout_until": None, "remaining_attempts": max_attempts}

        attempts = user.get("failed_login_attempts", 0) + 1
        now = datetime.now(timezone.utc)
        updates: dict[str, Any] = {
            "failed_login_attempts": attempts,
            "updated_at": now,
        }

        locked = False
        lockout_until = None
        if attempts >= max_attempts:
            locked = True
            lockout_until = now + timedelta(minutes=lockout_minutes)
            updates["locked_until"] = lockout_until
            updates["lockout_until"] = lockout_until

        await self.collection.update_one({"_id": object_id}, {"$set": updates})
        return {
            "failed_attempts": attempts,
            "locked": locked,
            "locked_until": lockout_until,
            "lockout_until": lockout_until,
            "remaining_attempts": max(0, max_attempts - attempts),
        }

    async def update_password(self, user_id: str, new_password_hash: str) -> bool:
        object_id = self.parse_id(user_id)
        if not object_id:
            return False
        now = datetime.now(timezone.utc)
        res = await self.collection.update_one(
            {"_id": object_id},
            {
                "$set": {
                    "password_hash": new_password_hash,
                    "failed_login_attempts": 0,
                    "lockout_until": None,
                    "updated_at": now,
                }
            },
        )
        return res.modified_count > 0
