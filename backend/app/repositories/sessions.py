from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.collection import AsyncCollection


def serialize_session(document: dict[str, Any]) -> dict[str, Any]:
    result = dict(document)
    result["id"] = str(result.pop("_id"))
    return result


class SessionRepository:
    def __init__(self, collection: AsyncCollection):
        self.collection = collection

    @staticmethod
    def parse_id(session_id: str) -> ObjectId | None:
        if not ObjectId.is_valid(session_id):
            return None
        return ObjectId(session_id)

    async def create_session(
        self,
        user_id: str,
        refresh_token_hash: str,
        expires_at: datetime,
        session_id: str | None = None,
        remember_me: bool = False,
        ip: str = "",
        user_agent: str = "",
        ip_address: str = "",
    ) -> dict[str, Any]:
        import uuid

        now = datetime.now(timezone.utc)
        resolved_ip = ip or ip_address or ""
        doc = {
            "session_id": session_id or uuid.uuid4().hex,
            "user_id": str(user_id),
            "refresh_token_hash": refresh_token_hash,
            "remember_me": bool(remember_me),
            "ip": resolved_ip[:45],
            "ip_address": resolved_ip[:45],
            "user_agent": (user_agent or "")[:256],
            "created_at": now,
            "expires_at": expires_at,
            "revoked": False,
            "revoked_at": None,
        }
        res = await self.collection.insert_one(doc)
        saved = await self.collection.find_one({"_id": res.inserted_id})
        return serialize_session(saved)

    async def get_by_session_id(self, session_id: str) -> dict[str, Any] | None:
        doc = await self.collection.find_one({"session_id": session_id})
        if not doc:
            object_id = self.parse_id(session_id)
            if object_id:
                doc = await self.collection.find_one({"_id": object_id})
        return serialize_session(doc) if doc else None

    async def get_by_token_hash(self, refresh_token_hash: str) -> dict[str, Any] | None:
        doc = await self.collection.find_one({"refresh_token_hash": refresh_token_hash})
        return serialize_session(doc) if doc else None

    async def get_by_previous_token_hash(
        self, previous_hash: str
    ) -> dict[str, Any] | None:
        doc = await self.collection.find_one(
            {"previous_refresh_token_hash": previous_hash}
        )
        return serialize_session(doc) if doc else None

    async def rotate_refresh_token(
        self,
        session_id: str,
        old_token_hash: str,
        new_token_hash: str,
        new_expires_at: datetime,
    ) -> bool:
        now = datetime.now(timezone.utc)
        res = await self.collection.update_one(
            {"session_id": session_id, "refresh_token_hash": old_token_hash},
            {
                "$set": {
                    "refresh_token_hash": new_token_hash,
                    "previous_refresh_token_hash": old_token_hash,
                    "expires_at": new_expires_at,
                    "updated_at": now,
                }
            },
        )
        return res.modified_count > 0

    async def revoke_session(self, session_id: str) -> bool:
        now = datetime.now(timezone.utc)
        res = await self.collection.update_one(
            {"session_id": session_id},
            {"$set": {"revoked": True, "revoked_at": now}},
        )
        if res.modified_count > 0:
            return True
        object_id = self.parse_id(session_id)
        if object_id:
            res = await self.collection.update_one(
                {"_id": object_id},
                {"$set": {"revoked": True, "revoked_at": now}},
            )
            return res.modified_count > 0
        return False

    async def revoke_all_for_user(self, user_id: str) -> int:
        now = datetime.now(timezone.utc)
        res = await self.collection.update_many(
            {"user_id": str(user_id), "revoked": False},
            {"$set": {"revoked": True, "revoked_at": now}},
        )
        return res.modified_count

    async def get_active_sessions_for_user(self, user_id: str) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        cursor = self.collection.find(
            {
                "user_id": str(user_id),
                "revoked": False,
                "expires_at": {"$gt": now},
            }
        ).sort("created_at", -1)
        return [serialize_session(doc) async for doc in cursor]

    async def count_active_sessions(self) -> int:
        now = datetime.now(timezone.utc)
        return await self.collection.count_documents(
            {"revoked": False, "expires_at": {"$gt": now}}
        )

    async def count_active_sessions_by_user(
        self, user_ids: list[str] | None = None
    ) -> dict[str, int]:
        now = datetime.now(timezone.utc)
        match_stage: dict[str, Any] = {
            "revoked": False,
            "expires_at": {"$gt": now},
        }
        if user_ids is not None:
            if not user_ids:
                return {}
            match_stage["user_id"] = {"$in": [str(uid) for uid in user_ids]}
        pipeline = [
            {"$match": match_stage},
            {"$group": {"_id": "$user_id", "count": {"$sum": 1}}},
        ]
        cursor = await self.collection.aggregate(pipeline)
        return {str(doc["_id"]): int(doc["count"]) async for doc in cursor}
