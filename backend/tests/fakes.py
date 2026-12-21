from __future__ import annotations

import re
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from typing import Any

from app.core.user_context import DEFAULT_CURRENT_USER_ID
from bson import ObjectId


class FakeTransactionRepository:
    def __init__(self, documents: list[dict[str, Any]] | None = None):
        self.documents = {
            int(document["id"]): deepcopy(document) for document in (documents or [])
        }
        self.next_id = max(self.documents, default=0) + 1

    async def create(
        self,
        document: dict[str, Any],
        *,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any]:
        saved = deepcopy(document)
        saved["user_id"] = user_id
        saved["vector_index_status"] = "pending"
        saved.setdefault("created_at", datetime.now(timezone.utc).isoformat())
        if "fingerprint" not in saved:
            from app.services.importing.deduplication import (
                compute_row_fingerprint,
                compute_row_fingerprint_base,
            )

            base_key = compute_row_fingerprint_base(
                user_id=user_id,
                date_str=str(saved.get("date", "")),
                description=str(saved.get("description", "")),
                amount=float(saved.get("amount", 0.0)),
                tx_type=str(saved.get("transaction_type", "expense")),
            )
            count = sum(
                1
                for d in self.documents.values()
                if self._belongs_to_user(d, user_id)
                and d.get("fingerprint_base") == base_key
            )
            saved["fingerprint_base"] = base_key
            saved["occurrence"] = count + 1
            saved["fingerprint"] = compute_row_fingerprint(base_key, count + 1)
        saved["id"] = self.next_id
        self.next_id += 1
        self.documents[saved["id"]] = saved
        return deepcopy(saved)

    async def find_recent_identical(
        self,
        *,
        user_id: str,
        amount: float,
        category: str,
        date: str,
        transaction_type: str,
        within_seconds: float,
    ) -> bool:
        cutoff = (
            datetime.now(timezone.utc) - timedelta(seconds=within_seconds)
        ).isoformat()
        for doc in self.documents.values():
            if self._belongs_to_user(doc, user_id):
                if (
                    float(doc.get("amount", 0)) == float(amount)
                    and doc.get("category") == category
                    and str(doc.get("date")) == str(date)
                    and doc.get("transaction_type") == transaction_type
                    and doc.get("created_at", "") >= cutoff
                ):
                    return True
        return False

    async def list(
        self,
        filters: dict[str, Any],
        *,
        user_id: str = DEFAULT_CURRENT_USER_ID,
        limit: int,
        skip: int,
        sort_descending: bool = True,
        sort_by: list[tuple[str, int]] | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        items = [
            deepcopy(document)
            for document in self.documents.values()
            if self._belongs_to_user(document, user_id)
            and all(
                self._matches(document, key, value) for key, value in filters.items()
            )
        ]
        if sort_by:
            for field, direction in reversed(sort_by):
                items.sort(
                    key=lambda doc: doc.get(field, 0),
                    reverse=(direction == -1),
                )
        else:
            items.sort(
                key=lambda document: (
                    str(document.get("date", "")),
                    int(
                        document.get("id", 0)
                        if isinstance(document.get("id"), int)
                        else 0
                    ),
                ),
                reverse=sort_descending,
            )
        return items[skip : skip + limit], len(items)

    async def get(
        self,
        transaction_id: int,
        *,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any] | None:
        document = self.documents.get(transaction_id)
        if document is not None and not self._belongs_to_user(document, user_id):
            return None
        return deepcopy(document) if document is not None else None

    async def update(
        self,
        transaction_id: int,
        changes: dict[str, Any],
        *,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any] | None:
        if transaction_id not in self.documents:
            return None
        if not self._belongs_to_user(self.documents[transaction_id], user_id):
            return None
        self.documents[transaction_id].update(deepcopy(changes))
        self.documents[transaction_id].update(
            {"user_id": user_id, "vector_index_status": "pending"}
        )
        self.documents[transaction_id].pop("vector_indexed_at", None)
        self.documents[transaction_id].pop("vector_text_hash", None)
        return await self.get(transaction_id, user_id=user_id)

    async def replace(
        self,
        transaction_id: int,
        document: dict[str, Any],
        *,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any] | None:
        if transaction_id not in self.documents:
            return None
        if not self._belongs_to_user(self.documents[transaction_id], user_id):
            return None
        replacement = deepcopy(document)
        replacement["user_id"] = user_id
        replacement["vector_index_status"] = "pending"
        replacement["id"] = transaction_id
        self.documents[transaction_id] = replacement
        return await self.get(transaction_id, user_id=user_id)

    async def delete(
        self,
        transaction_id: int,
        *,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> bool:
        if transaction_id in self.documents and not self._belongs_to_user(
            self.documents[transaction_id], user_id
        ):
            return False
        return self.documents.pop(transaction_id, None) is not None

    async def mark_vector_indexed(
        self,
        *,
        transaction_id: str | int,
        user_id: str,
        text_hash: str,
        indexed_at: str,
    ) -> bool:
        try:
            identifier = int(transaction_id)
        except (TypeError, ValueError):
            return False
        document = self.documents.get(identifier)
        if document is None or not self._belongs_to_user(document, user_id):
            return False
        document.update(
            {
                "vector_index_status": "indexed",
                "vector_text_hash": text_hash,
                "vector_indexed_at": indexed_at,
            }
        )
        return True

    @staticmethod
    def _belongs_to_user(document: dict[str, Any], user_id: str) -> bool:
        return document.get("user_id") == str(user_id).strip()

    @staticmethod
    def _matches(document: dict[str, Any], key: str, value: Any) -> bool:
        if key == "$or" and isinstance(value, list):
            return any(
                all(
                    FakeTransactionRepository._matches(document, k, v)
                    for k, v in clause.items()
                )
                for clause in value
            )
        if isinstance(value, dict):
            if "$regex" in value:
                pattern = value["$regex"]
                flags = re.IGNORECASE if "i" in value.get("$options", "") else 0
                actual = str(document.get(key, ""))
                return bool(re.search(pattern, actual, flags))
            actual = document.get(key)
            return all(
                (actual >= bound if operator == "$gte" else actual <= bound)
                for operator, bound in value.items()
            )
        return document.get(key) == value


class FakeBudgetRepository:
    def __init__(
        self,
        documents: list[dict[str, Any]] | None = None,
        *,
        spent_amount_value: float = 0.0,
        transaction_repository: FakeTransactionRepository | None = None,
    ):
        self.documents = {
            str(document.get("id", ObjectId())): deepcopy(document)
            for document in (documents or [])
        }
        self.spent_amount_value = spent_amount_value
        self.transaction_repository = transaction_repository

    @staticmethod
    def parse_id(budget_id: str) -> ObjectId | None:
        return ObjectId(budget_id) if ObjectId.is_valid(budget_id) else None

    async def create(
        self,
        document: dict[str, Any],
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any]:
        budget_id = str(ObjectId())
        saved = deepcopy(document)
        saved["id"] = budget_id
        saved["user_id"] = user_id
        self.documents[budget_id] = saved
        return deepcopy(saved)

    @staticmethod
    def _belongs_to_user(document: dict[str, Any], user_id: str) -> bool:
        return document.get("user_id") == str(user_id).strip()

    async def get(
        self,
        budget_id: str,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any] | None:
        document = self.documents.get(budget_id)
        if document is None or not self._belongs_to_user(document, user_id):
            return None
        return deepcopy(document)

    async def list(
        self,
        *,
        limit: int,
        skip: int,
        month: str | None = None,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> tuple[list[dict[str, Any]], int]:
        from app.repositories.budgets import budget_overlaps_month

        items = [
            item
            for item in self.documents.values()
            if self._belongs_to_user(item, user_id)
            and (not month or budget_overlaps_month(item, month))
        ]
        return deepcopy(items[skip : skip + limit]), len(items)

    async def allocation_conflict(
        self,
        budget: dict[str, Any],
        *,
        exclude_budget_id: str | None = None,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any] | None:
        candidate_is_global = budget.get(
            "transaction_type"
        ) == "all" and not budget.get("category")
        existing = [
            item
            for item in self.documents.values()
            if item.get("id") != exclude_budget_id
            and (
                item.get("user_id", DEFAULT_CURRENT_USER_ID) == user_id
                or user_id == DEFAULT_CURRENT_USER_ID
            )
        ]
        globals_ = [
            item
            for item in existing
            if item.get("transaction_type") == "all" and not item.get("category")
        ]
        if candidate_is_global:
            globals_.append(budget)
        for global_budget in globals_:
            specific = [
                item
                for item in existing
                if not (
                    item.get("transaction_type") == "all" and not item.get("category")
                )
            ]
            if not candidate_is_global:
                specific.append(budget)
            allocated = round(sum(float(item["amount"]) for item in specific), 2)
            limit = float(global_budget["amount"])
            if allocated > limit:
                return {
                    "limit": limit,
                    "allocated": allocated,
                    "budgets": [
                        {
                            "name": item.get("name")
                            or item.get("category")
                            or "Budget",
                            "amount": float(item["amount"]),
                        }
                        for item in specific
                    ],
                }
        return None

    async def update(
        self,
        budget_id: str,
        changes: dict[str, Any],
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any] | None:
        if budget_id not in self.documents:
            return None
        self.documents[budget_id].update(deepcopy(changes))
        return await self.get(budget_id, user_id=user_id)

    async def delete(
        self,
        budget_id: str,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> bool:
        doc = self.documents.get(budget_id)
        if doc is None or not self._belongs_to_user(doc, user_id):
            return False
        return self.documents.pop(budget_id, None) is not None

    async def spent_amount(
        self,
        *,
        start_date: str,
        end_date: str,
        category: str | None,
        transaction_type: str = "expense",
        user_id: str = DEFAULT_CURRENT_USER_ID,
        exclude_transaction_id: int | None = None,
    ) -> float:
        if self.transaction_repository is not None:
            from app.repositories.budgets import _category_values

            cat_vals = _category_values(category)
            total = 0.0
            for tx in self.transaction_repository.documents.values():
                tx_id = tx.get("id") or tx.get("_id")
                if (
                    exclude_transaction_id is not None
                    and tx_id == exclude_transaction_id
                ):
                    continue
                tx_date = str(tx.get("date", ""))
                if not (start_date <= tx_date <= end_date):
                    continue
                tx_type = tx.get("transaction_type")
                if transaction_type == "all":
                    from app.domain.transaction_types import CASH_OUT_TYPES

                    if tx_type not in CASH_OUT_TYPES:
                        continue
                elif tx_type != transaction_type:
                    continue
                tx_cat = (tx.get("category") or "").strip().lower()
                if cat_vals and (not tx_cat or tx_cat not in cat_vals):
                    continue
                total += float(tx.get("amount", 0.0))
            return round(total, 2)
        return self.spent_amount_value

    async def get_monthly_budget_status(
        self,
        *,
        date: str,
        category: str | None,
        transaction_type: str,
        user_id: str = DEFAULT_CURRENT_USER_ID,
        exclude_transaction_id: int | None = None,
    ) -> dict[str, Any]:
        from datetime import date as Date

        from app.core.config import get_settings
        from app.repositories.budgets import _category_values, period_end

        dt = Date.fromisoformat(str(date)[:10])
        month_start = Date(dt.year, dt.month, 1).isoformat()
        month_end = period_end(Date(dt.year, dt.month, 1), "monthly").isoformat()
        month_name = dt.strftime("%B %Y")

        from app.domain.transaction_types import CASH_IN_TYPES

        if transaction_type in CASH_IN_TYPES:
            settings = get_settings()
            return {
                "has_budget": False,
                "month": month_name,
                "allocated_budget": None,
                "spent_amount": 0.0,
                "remaining_budget": None,
                "max_allowed": settings.max_inflow_amount,
                "warning": None,
            }

        clean_category = category.strip().lower() if category else None
        matching_budgets = []
        for b in self.documents.values():
            b_start = str(b.get("start_date", ""))
            b_end = str(
                b.get("end_date") or period_end(Date.fromisoformat(b_start)).isoformat()
            )
            if not (b_start <= month_end and b_end >= month_start):
                continue
            b_type = b.get("transaction_type", "expense")
            if b_type != "all" and b_type != transaction_type:
                continue
            cat_vals = _category_values(b.get("category"))
            if cat_vals and (not clean_category or clean_category not in cat_vals):
                continue
            matching_budgets.append(b)

        if not matching_budgets:
            settings = get_settings()
            return {
                "has_budget": False,
                "month": month_name,
                "allocated_budget": None,
                "spent_amount": 0.0,
                "remaining_budget": None,
                "max_allowed": settings.max_outflow_amount_without_budget,
                "warning": f"No budget set for {month_name}.",
            }

        candidate_statuses = []
        for budget in matching_budgets:
            b_start = str(budget.get("start_date", ""))
            b_end = str(
                budget.get("end_date")
                or period_end(Date.fromisoformat(b_start)).isoformat()
            )
            eff_start = max(b_start, month_start)
            eff_end = min(b_end, month_end)
            spent = await self.spent_amount(
                start_date=eff_start,
                end_date=eff_end,
                category=budget.get("category"),
                transaction_type=budget.get("transaction_type", "expense"),
                user_id=user_id,
                exclude_transaction_id=exclude_transaction_id,
            )
            alloc = float(budget["amount"])
            rem = round(alloc - spent, 2)
            candidate_statuses.append(
                {
                    "budget": budget,
                    "allocated_budget": alloc,
                    "spent_amount": spent,
                    "remaining_budget": rem,
                    "max_allowed": max(0.0, rem),
                }
            )
        candidate_statuses.sort(key=lambda x: x["remaining_budget"])
        most = candidate_statuses[0]
        return {
            "has_budget": True,
            "month": month_name,
            "allocated_budget": most["allocated_budget"],
            "spent_amount": most["spent_amount"],
            "remaining_budget": most["remaining_budget"],
            "max_allowed": most["max_allowed"],
            "warning": None,
            "budget_name": most["budget"].get("name", "Budget"),
        }

    async def budget_violations(
        self,
        *,
        date: str,
        category: str,
        transaction_type: str,
        amount: float,
        user_id: str = DEFAULT_CURRENT_USER_ID,
        exclude_transaction_id: int | None = None,
        additional_transactions: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        status = await self.get_monthly_budget_status(
            date=date,
            category=category,
            transaction_type=transaction_type,
            user_id=user_id,
            exclude_transaction_id=exclude_transaction_id,
        )
        if not status["has_budget"]:
            return []
        projected = round(status["spent_amount"] + amount, 2)
        if projected > status["allocated_budget"]:
            return [
                {
                    "name": status.get("budget_name", "Budget"),
                    "amount": status["allocated_budget"],
                    "projected": projected,
                }
            ]
        return []


class FakeGoalRepository:
    def __init__(self, documents: list[dict[str, Any]] | None = None):
        self.documents = {
            str(document.get("id", ObjectId())): deepcopy(document)
            for document in (documents or [])
        }

    @staticmethod
    def parse_id(goal_id: str) -> ObjectId | None:
        return ObjectId(goal_id) if ObjectId.is_valid(goal_id) else None

    async def create(
        self,
        document: dict[str, Any],
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any]:
        goal_id = str(ObjectId())
        saved = deepcopy(document)
        saved["id"] = goal_id
        saved["user_id"] = user_id
        self.documents[goal_id] = saved
        return deepcopy(saved)

    @staticmethod
    def _belongs_to_user(document: dict[str, Any], user_id: str) -> bool:
        return document.get("user_id") == str(user_id).strip()

    async def get(
        self,
        goal_id: str,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any] | None:
        document = self.documents.get(goal_id)
        if document is None or not self._belongs_to_user(document, user_id):
            return None
        return deepcopy(document)

    async def list(
        self,
        filters: dict[str, Any],
        user_id: str = DEFAULT_CURRENT_USER_ID,
        *,
        min_date: str | None = None,
        limit: int,
        skip: int,
    ) -> tuple[list[dict[str, Any]], int]:
        items = [
            document
            for document in self.documents.values()
            if self._belongs_to_user(document, user_id)
            and all(document.get(key) == value for key, value in filters.items())
            and (
                not min_date
                or not document.get("target_date")
                or str(document["target_date"])[:10] >= min_date
            )
        ]
        return deepcopy(items[skip : skip + limit]), len(items)

    async def update(
        self,
        goal_id: str,
        changes: dict[str, Any],
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> dict[str, Any] | None:
        if goal_id not in self.documents or not self._belongs_to_user(
            self.documents[goal_id], user_id
        ):
            return None
        self.documents[goal_id].update(deepcopy(changes))
        return await self.get(goal_id, user_id=user_id)

    async def delete(
        self,
        goal_id: str,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> bool:
        doc = self.documents.get(goal_id)
        if doc is None or not self._belongs_to_user(doc, user_id):
            return False
        return self.documents.pop(goal_id, None) is not None


class FakeAnalyticsRepository:
    def __init__(self, rows: list[dict[str, Any]] | None = None):
        self.rows = rows or []

    async def grouped_rows(
        self,
        *,
        start_date: date,
        end_date: date,
        user_id: str = DEFAULT_CURRENT_USER_ID,
    ) -> list[dict[str, Any]]:
        return deepcopy(self.rows)


class FakeRAGDocumentRepository:
    def __init__(self):
        self.documents: dict[tuple[str, str], dict[str, Any]] = {}

    async def upsert_source(self, document: dict[str, Any]):
        key = (document["user_id"], document["normalized_filename"])
        saved = deepcopy(document)
        doc_id = str(saved.get("doc_id") or saved.get("document_id") or "")
        if doc_id:
            saved["doc_id"] = doc_id
            saved["document_id"] = doc_id
        source = str(saved.get("source") or saved.get("original_filename") or "")
        if source:
            saved["source"] = source
            saved["original_filename"] = source
        status = str(
            saved.get("status") or saved.get("vector_index_status") or "processing"
        )
        saved["status"] = status
        saved["vector_index_status"] = status
        chunks = int(saved.get("chunk_count") or saved.get("chunks_created") or 0)
        saved["chunk_count"] = chunks
        saved["chunks_created"] = chunks
        saved["collection_name"] = str(
            saved.get("collection_name")
            or saved.get("chroma_collection")
            or "finsight_knowledge"
        )
        saved["chroma_collection"] = saved["collection_name"]
        self.documents[key] = saved
        return deepcopy(saved)

    async def get(self, *, user_id: str, doc_id: str):
        return next(
            (
                deepcopy(item)
                for item in self.documents.values()
                if item["user_id"] == user_id
                and (item.get("doc_id") == doc_id or item.get("document_id") == doc_id)
            ),
            None,
        )

    async def mark_indexed(
        self,
        *,
        user_id: str,
        doc_id: str,
        content_hash: str,
        indexed_at: str,
        embedding_model: str,
        chunks_created: int,
        collection_name: str | None = None,
    ) -> bool:
        for item in self.documents.values():
            if (
                item["user_id"] == user_id
                and (item.get("doc_id") == doc_id or item.get("document_id") == doc_id)
                and item.get("content_hash") == content_hash
            ):
                item.update(
                    {
                        "status": "completed",
                        "vector_index_status": "completed",
                        "vector_indexed_at": indexed_at,
                        "indexed_at": indexed_at,
                        "embedding_model": embedding_model,
                        "chunks_created": chunks_created,
                        "chunk_count": chunks_created,
                        "collection_name": collection_name or "finsight_knowledge",
                        "chroma_collection": collection_name or "finsight_knowledge",
                    }
                )
                return True
        return False

    async def mark_failed(
        self,
        *,
        user_id: str,
        doc_id: str,
        error_message: str,
    ) -> bool:
        for item in self.documents.values():
            if item["user_id"] == user_id and (
                item.get("doc_id") == doc_id or item.get("document_id") == doc_id
            ):
                item.update(
                    {
                        "status": "failed",
                        "vector_index_status": "failed",
                        "error_message": error_message,
                    }
                )
                return True
        return False

    async def delete(self, *, user_id: str, doc_id: str) -> bool:
        key = next(
            (
                key
                for key, item in self.documents.items()
                if item["user_id"] == user_id
                and (item.get("doc_id") == doc_id or item.get("document_id") == doc_id)
            ),
            None,
        )
        if key is None:
            return False
        del self.documents[key]
        return True

    async def list_for_user(self, user_id: str):
        return [
            deepcopy(item)
            for item in self.documents.values()
            if item["user_id"] == user_id
        ]


class FakeUserRepository:
    def __init__(self, users: list[dict[str, Any]] | None = None):
        self.users: dict[str, dict[str, Any]] = {}
        for u in users or []:
            doc = deepcopy(u)
            uid = str(doc.get("id") or doc.get("_id") or ObjectId())
            doc["id"] = uid
            doc["username_lower"] = doc.get(
                "username_lower", doc.get("username", "").lower()
            )
            doc["email"] = doc.get("email", "").lower()
            self.users[uid] = doc

    async def create(self, user_data: dict[str, Any]) -> dict[str, Any]:
        from pymongo.errors import DuplicateKeyError

        doc = deepcopy(user_data)
        username = doc["username"].strip()
        username_lower = username.lower()
        email = doc["email"].strip().lower()

        # Check unique constraints
        for existing in self.users.values():
            if existing.get("email") == email:
                raise DuplicateKeyError(
                    f"E11000 duplicate key error collection: users index: users_email_unique dup key: {{ email: '{email}' }}"
                )
            if existing.get("username_lower") == username_lower:
                raise DuplicateKeyError(
                    f"E11000 duplicate key error collection: users index: users_username_lower_unique dup key: {{ username_lower: '{username_lower}' }}"
                )

        now = datetime.now(timezone.utc)
        doc.setdefault("created_at", now)
        doc.setdefault("failed_login_attempts", 0)
        doc.setdefault("locked_until", None)
        doc.setdefault("last_login_at", None)
        doc.setdefault("is_active", True)
        doc.setdefault("role", "user")
        doc["username"] = username
        doc["username_lower"] = username_lower
        doc["email"] = email
        uid = str(ObjectId())
        doc["id"] = uid
        self.users[uid] = deepcopy(doc)
        return deepcopy(doc)

    async def get_by_id(self, user_id: str) -> dict[str, Any] | None:
        user = self.users.get(str(user_id))
        return deepcopy(user) if user else None

    async def get_by_email(self, email: str) -> dict[str, Any] | None:
        norm_email = email.strip().lower()
        for u in self.users.values():
            if u.get("email") == norm_email:
                return deepcopy(u)
        return None

    async def get_by_username(self, username: str) -> dict[str, Any] | None:
        norm_username = username.strip().lower()
        for u in self.users.values():
            if u.get("username_lower") == norm_username:
                return deepcopy(u)
        return None

    async def get_by_identifier(self, identifier: str) -> dict[str, Any] | None:
        clean = identifier.strip()
        if "@" in clean:
            return await self.get_by_email(clean)
        return await self.get_by_username(clean)

    async def record_login_success(self, user_id: str) -> None:
        user = self.users.get(str(user_id))
        if user:
            user["failed_login_attempts"] = 0
            user["locked_until"] = None
            user["lockout_until"] = None
            user["last_login_at"] = datetime.now(timezone.utc)

    async def record_login_failure(
        self,
        user_id: str,
        max_attempts: int = 5,
        lockout_minutes: int = 15,
    ) -> dict[str, Any]:
        user = self.users.get(str(user_id))
        if not user:
            return {
                "failed_attempts": 0,
                "locked": False,
                "locked_until": None,
                "lockout_until": None,
                "remaining_attempts": max_attempts,
            }

        attempts = user.get("failed_login_attempts", 0) + 1
        user["failed_login_attempts"] = attempts

        locked = False
        lockout_until = None
        if attempts >= max_attempts:
            locked = True
            lockout_until = datetime.now(timezone.utc) + timedelta(
                minutes=lockout_minutes
            )
            user["locked_until"] = lockout_until
            user["lockout_until"] = lockout_until

        return {
            "failed_attempts": attempts,
            "locked": locked,
            "locked_until": lockout_until,
            "lockout_until": lockout_until,
            "remaining_attempts": max(0, max_attempts - attempts),
        }

    async def update_password(self, user_id: str, new_password_hash: str) -> bool:
        user = self.users.get(str(user_id))
        if not user:
            return False
        user["password_hash"] = new_password_hash
        user["failed_login_attempts"] = 0
        user["locked_until"] = None
        user["lockout_until"] = None
        user["updated_at"] = datetime.now(timezone.utc)
        return True

    async def delete(self, user_id: str) -> bool:
        uid = str(user_id)
        if uid in self.users:
            del self.users[uid]
            return True
        return False

    async def list_users(
        self,
        *,
        search: str | None = None,
        role: str | None = None,
        is_active: bool | None = None,
        skip: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        items = []
        needle = search.strip().lower() if search and search.strip() else None
        for u in self.users.values():
            u_role = u.get("role", "user")
            u_active = bool(u.get("is_active", True))
            if role and u_role != role:
                continue
            if is_active is not None and u_active != is_active:
                continue
            if needle:
                if needle not in u.get("username_lower", "") and needle not in u.get(
                    "email", ""
                ):
                    continue
            copy_u = deepcopy(u)
            copy_u.setdefault("role", "user")
            items.append(copy_u)
        total = len(items)
        return items[skip : skip + limit], total

    async def update_role(self, user_id: str, role: str) -> dict[str, Any] | None:
        user = self.users.get(str(user_id))
        if not user:
            return None
        user["role"] = role
        user["updated_at"] = datetime.now(timezone.utc)
        copy_u = deepcopy(user)
        copy_u.setdefault("role", "user")
        return copy_u

    async def update_active_status(
        self, user_id: str, is_active: bool
    ) -> dict[str, Any] | None:
        user = self.users.get(str(user_id))
        if not user:
            return None
        user["is_active"] = bool(is_active)
        user["updated_at"] = datetime.now(timezone.utc)
        copy_u = deepcopy(user)
        copy_u.setdefault("role", "user")
        return copy_u

    async def count_users_summary(self) -> dict[str, int]:
        total = len(self.users)
        active = sum(1 for u in self.users.values() if u.get("is_active", True))
        admins = sum(1 for u in self.users.values() if u.get("role", "user") == "admin")
        active_admins = sum(
            1
            for u in self.users.values()
            if u.get("role", "user") == "admin" and u.get("is_active", True)
        )
        return {
            "total_users": total,
            "active_users": active,
            "inactive_users": max(0, total - active),
            "admin_count": admins,
            "active_admin_count": active_admins,
            "regular_user_count": max(0, total - admins),
        }


class FakeSessionRepository:
    def __init__(self, sessions: list[dict[str, Any]] | None = None):
        self.sessions: dict[str, dict[str, Any]] = {}
        for s in sessions or []:
            doc = deepcopy(s)
            sid = doc.get("session_id") or str(ObjectId())
            doc["session_id"] = sid
            doc["id"] = sid
            self.sessions[sid] = doc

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
        sid = session_id or uuid.uuid4().hex
        resolved_ip = ip or ip_address or ""
        doc = {
            "id": sid,
            "session_id": sid,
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
        self.sessions[sid] = deepcopy(doc)
        return deepcopy(doc)

    async def get_by_session_id(self, session_id: str) -> dict[str, Any] | None:
        doc = self.sessions.get(str(session_id))
        return deepcopy(doc) if doc else None

    async def get_by_token_hash(self, refresh_token_hash: str) -> dict[str, Any] | None:
        for s in self.sessions.values():
            if s.get("refresh_token_hash") == refresh_token_hash:
                return deepcopy(s)
        return None

    async def get_by_previous_token_hash(
        self, previous_hash: str
    ) -> dict[str, Any] | None:
        for s in self.sessions.values():
            if s.get("previous_refresh_token_hash") == previous_hash:
                return deepcopy(s)
        return None

    async def rotate_refresh_token(
        self,
        session_id: str,
        old_token_hash: str,
        new_token_hash: str,
        new_expires_at: datetime,
    ) -> bool:
        session = self.sessions.get(str(session_id))
        if not session or session.get("refresh_token_hash") != old_token_hash:
            return False
        session["previous_refresh_token_hash"] = old_token_hash
        session["refresh_token_hash"] = new_token_hash
        session["expires_at"] = new_expires_at
        return True

    async def revoke_session(self, session_id: str) -> bool:
        session = self.sessions.get(str(session_id))
        if not session:
            return False
        session["revoked"] = True
        session["revoked_at"] = datetime.now(timezone.utc)
        return True

    async def revoke_all_for_user(self, user_id: str) -> int:
        count = 0
        now = datetime.now(timezone.utc)
        for s in self.sessions.values():
            if s.get("user_id") == str(user_id) and not s.get("revoked"):
                s["revoked"] = True
                s["revoked_at"] = now
                count += 1
        return count

    async def get_active_sessions_for_user(self, user_id: str) -> list[dict[str, Any]]:
        now = datetime.now(timezone.utc)
        active = []
        for s in self.sessions.values():
            if s.get("user_id") != str(user_id) or s.get("revoked"):
                continue
            exp = s.get("expires_at")
            if exp and exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp and exp > now:
                active.append(deepcopy(s))
        active.sort(
            key=lambda item: (
                item.get("created_at") or datetime.min.replace(tzinfo=timezone.utc)
            ),
            reverse=True,
        )
        return active

    async def count_active_sessions(self) -> int:
        now = datetime.now(timezone.utc)
        count = 0
        for s in self.sessions.values():
            exp = s.get("expires_at")
            if exp and exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if not s.get("revoked") and exp and exp > now:
                count += 1
        return count

    async def count_active_sessions_by_user(
        self, user_ids: list[str] | None = None
    ) -> dict[str, int]:
        now = datetime.now(timezone.utc)
        allowed = {str(uid) for uid in user_ids} if user_ids is not None else None
        counts: dict[str, int] = {}
        for s in self.sessions.values():
            uid = str(s.get("user_id", ""))
            if allowed is not None and uid not in allowed:
                continue
            exp = s.get("expires_at")
            if exp and exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if not s.get("revoked") and exp and exp > now:
                counts[uid] = counts.get(uid, 0) + 1
        return counts
