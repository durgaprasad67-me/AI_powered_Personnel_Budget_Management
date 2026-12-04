from typing import Any

from bson import ObjectId
from pymongo.asynchronous.collection import AsyncCollection

from app.core.user_context import DEFAULT_CURRENT_USER_ID, build_user_scope_filter


def _user_scope(user_id: str) -> dict[str, Any]:
    return build_user_scope_filter(user_id or DEFAULT_CURRENT_USER_ID)


def _scoped_filter(filters: dict[str, Any], user_id: str) -> dict[str, Any]:
    scope = _user_scope(user_id)
    if "$or" in scope:
        clauses = [scope, filters] if filters else [scope]
        return clauses[0] if len(clauses) == 1 else {"$and": clauses}
    return {**filters, **scope}


def serialize_goal(document: dict[str, Any]) -> dict[str, Any]:
    result = dict(document)
    result["id"] = str(result.pop("_id"))
    return result


class GoalRepository:
    def __init__(self, collection: AsyncCollection):
        self.collection = collection

    @staticmethod
    def parse_id(goal_id: str) -> ObjectId | None:
        if not ObjectId.is_valid(goal_id):
            return None
        return ObjectId(goal_id)

    async def create(
        self,
        document: dict[str, Any],
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any] | None:
        doc = dict(document)
        doc.setdefault("user_id", (user_id or DEFAULT_CURRENT_USER_ID).strip())
        result = await self.collection.insert_one(doc)
        saved = await self.collection.find_one({"_id": result.inserted_id})
        return serialize_goal(saved) if saved is not None else None

    async def get(
        self,
        goal_id: str,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any] | None:
        object_id = self.parse_id(goal_id)
        if object_id is None:
            return None
        query = _scoped_filter({"_id": object_id}, user_id)
        document = await self.collection.find_one(query)
        return serialize_goal(document) if document is not None else None

    async def list(
        self,
        filters: dict[str, Any],
        user_id: str = DEFAULT_CURRENT_USER_ID,
        *,
<<<<<<< HEAD
        limit: int,
        skip: int,
    ) -> tuple[list[dict[str, Any]], int]:
        scoped = _scoped_filter(filters, user_id)
=======
        min_date: str | None = None,
        limit: int,
        skip: int,
    ) -> tuple[list[dict[str, Any]], int]:
        effective_filters = dict(filters)
        if min_date:
            effective_filters["$or"] = [
                {"target_date": {"$gte": min_date}},
                {"target_date": None},
            ]
        scoped = _scoped_filter(effective_filters, user_id)
>>>>>>> dev
        total = await self.collection.count_documents(scoped)
        cursor = self.collection.find(scoped).sort("_id", -1).skip(skip).limit(limit)
        items = [serialize_goal(document) async for document in cursor]
        return items, total

    async def update(
        self,
        goal_id: str,
        changes: dict[str, Any],
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any] | None:
        object_id = self.parse_id(goal_id)
        if object_id is None:
            return None
        query = _scoped_filter({"_id": object_id}, user_id)
        result = await self.collection.update_one(
            query,
            {"$set": changes},
        )
        if result.matched_count == 0:
            return None
        return await self.get(goal_id, user_id=user_id)

    async def delete(
        self,
        goal_id: str,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> bool:
        object_id = self.parse_id(goal_id)
        if object_id is None:
            return False
        query = _scoped_filter({"_id": object_id}, user_id)
        result = await self.collection.delete_one(query)
        return result.deleted_count > 0
