import re
from datetime import datetime, timedelta, timezone
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.collection import AsyncCollection

from app.core.config import get_settings


def serialize_user(document: dict[str, Any]) -> dict[str, Any]:
    result = dict(document)
    result["id"] = str(result.pop("_id"))
    result.setdefault("role", "user")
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
        doc.setdefault("role", "user")
        username = doc["username"].strip()
        doc["username"] = username
        doc["username_lower"] = username.lower()
        doc["email"] = doc["email"].strip().lower()

        result = await self.collection.insert_one(doc)
        saved = await self.collection.find_one({"_id": result.inserted_id})
        return serialize_user(saved)

    async def get_by_id(self, user_id: str) -> dict[str, Any] | None:
        object_id = self.parse_id(user_id)
        if object_id is None:
            return None
        doc = await self.collection.find_one({"_id": object_id})
        if not doc:
            return None
        return serialize_user(doc)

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
        max_attempts: int | None = None,
        lockout_minutes: int | None = None,
    ) -> dict[str, Any]:
        settings = get_settings()
        max_attempts = (
            settings.login_max_attempts if max_attempts is None else max_attempts
        )
        lockout_minutes = (
            settings.login_lockout_minutes
            if lockout_minutes is None
            else lockout_minutes
        )
        object_id = self.parse_id(user_id)
        if not object_id:
            return {
                "failed_attempts": 0,
                "locked": False,
                "locked_until": None,
                "lockout_until": None,
                "remaining_attempts": max_attempts,
            }

        user = await self.collection.find_one({"_id": object_id})
        if not user:
            return {
                "failed_attempts": 0,
                "locked": False,
                "locked_until": None,
                "lockout_until": None,
                "remaining_attempts": max_attempts,
            }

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

    async def delete(self, user_id: str) -> bool:
        object_id = self.parse_id(user_id)
        if not object_id:
            return False
        res = await self.collection.delete_one({"_id": object_id})
        return res.deleted_count > 0

    async def list_users(
        self,
        *,
        search: str | None = None,
        role: str | None = None,
        is_active: bool | None = None,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        query: dict[str, Any] = {}
        if role in ("user", "admin"):
            if role == "user":
                query["$or"] = [{"role": "user"}, {"role": {"$exists": False}}]
            else:
                query["role"] = "admin"
        if is_active is not None:
            if is_active:
                query["is_active"] = {"$ne": False}
            else:
                query["is_active"] = False
        if search and search.strip():
            pattern = re.escape(search.strip())
            search_clause = {
                "$or": [
                    {"username_lower": {"$regex": pattern, "$options": "i"}},
                    {"email": {"$regex": pattern, "$options": "i"}},
                ]
            }
            if query:
                query = {"$and": [query, search_clause]}
            else:
                query = search_clause

        total = await self.collection.count_documents(query)
        cursor = (
            self.collection.find(query)
            .sort("created_at", -1)
            .skip(max(0, skip))
            .limit(max(1, min(limit, 200)))
        )
        return [serialize_user(doc) async for doc in cursor], total

    async def update_role(self, user_id: str, role: str) -> dict[str, Any] | None:
        object_id = self.parse_id(user_id)
        if not object_id:
            return None
        now = datetime.now(timezone.utc)
        res = await self.collection.update_one(
            {"_id": object_id},
            {"$set": {"role": role, "updated_at": now}},
        )
        if res.matched_count == 0:
            return None
        doc = await self.collection.find_one({"_id": object_id})
        return serialize_user(doc) if doc else None

    async def update_active_status(
        self, user_id: str, is_active: bool
    ) -> dict[str, Any] | None:
        object_id = self.parse_id(user_id)
        if not object_id:
            return None
        now = datetime.now(timezone.utc)
        res = await self.collection.update_one(
            {"_id": object_id},
            {"$set": {"is_active": bool(is_active), "updated_at": now}},
        )
        if res.matched_count == 0:
            return None
        doc = await self.collection.find_one({"_id": object_id})
        return serialize_user(doc) if doc else None

    async def count_users_summary(self) -> dict[str, int]:
        total = await self.collection.count_documents({})
        active = await self.collection.count_documents({"is_active": {"$ne": False}})
        admins = await self.collection.count_documents({"role": "admin"})
        active_admins = await self.collection.count_documents(
            {"role": "admin", "is_active": {"$ne": False}}
        )
        return {
            "total_users": total,
            "active_users": active,
            "inactive_users": max(0, total - active),
            "admin_count": admins,
            "active_admin_count": active_admins,
            "regular_user_count": max(0, total - admins),
        }
