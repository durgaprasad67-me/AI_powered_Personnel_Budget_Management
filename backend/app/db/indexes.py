from app.core.config import get_settings
from app.db.collections import (
    BUDGETS,
    FINANCIAL_GOALS,
    IMPORT_STAGING,
    IMPORTS,
    RAG_DOCUMENTS,
    SESSIONS,
    TRANSACTIONS,
    USERS,
)


async def ensure_indexes(database) -> None:
    # 1. Users collection indexes: unique email and case-insensitive username_lower
    users = database[USERS]
    # Backfill username_lower for any existing documents lacking it before creating unique index
    try:
        async for doc in users.find({"username_lower": {"$exists": False}}):
            if "username" in doc and doc["username"]:
                await users.update_one(
                    {"_id": doc["_id"]},
                    {"$set": {"username_lower": doc["username"].strip().lower()}},
                )
    except Exception:
        pass

    try:
        existing_user_indexes = await users.index_information()
        if "users_username_unique" in existing_user_indexes:
            await users.drop_index("users_username_unique")
    except Exception:
        pass

    await users.create_index(
        [("email", 1)],
        unique=True,
        name="users_email_unique",
    )
    await users.create_index(
        [("username_lower", 1)],
        unique=True,
        name="users_username_lower_unique",
    )
    try:
        await users.update_many(
            {"role": {"$exists": False}},
            {"$set": {"role": "user"}},
        )
    except Exception:
        pass
    await users.create_index(
        [("role", 1)],
        name="users_role",
    )

    # 2. Sessions collection indexes with TTL
    sessions = database[SESSIONS]
    await sessions.create_index(
        [("session_id", 1)],
        unique=True,
        name="sessions_session_id_unique",
    )
    await sessions.create_index(
        [("user_id", 1)],
        name="sessions_user_id",
    )
    await sessions.create_index(
        [("refresh_token_hash", 1)],
        name="sessions_refresh_token_hash",
    )
    await sessions.create_index(
        [("expires_at", 1)],
        expireAfterSeconds=0,
        name="sessions_expires_at_ttl",
    )

    # 3. Transactions collection indexes
    transactions = database[TRANSACTIONS]
    await transactions.create_index([("date", -1), ("_id", -1)])
    await transactions.create_index([("category", 1), ("date", -1), ("_id", -1)])
    await transactions.create_index(
        [("transaction_type", 1), ("date", -1), ("_id", -1)],
        name="transactions_type_date_id",
    )
    await transactions.create_index(
        [("user_id", 1)],
        name="transactions_user_id",
    )
    await transactions.create_index(
        [("user_id", 1), ("date", -1), ("_id", -1)],
        name="transactions_user_date_id",
    )
    await transactions.create_index(
        [("user_id", 1), ("fingerprint", 1)],
        name="transactions_user_fingerprint",
    )

    # 4. Budgets collection indexes
    budgets = database[BUDGETS]
    await budgets.create_index(
        [("user_id", 1)],
        name="budgets_user_id",
    )
    await budgets.create_index(
        [("user_id", 1), ("category", 1)],
        name="budgets_user_category",
    )

    # 5. Financial Goals collection indexes
    goals = database[FINANCIAL_GOALS]
    await goals.create_index(
        [("user_id", 1)],
        name="goals_user_id",
    )
    await goals.create_index(
        [("status", 1), ("_id", -1)],
        name="goals_status_id",
    )
    await goals.create_index(
        [("user_id", 1), ("status", 1), ("_id", -1)],
        name="goals_user_status_id",
    )

    # 6. RAG Documents collection indexes
    rag_documents = database[RAG_DOCUMENTS]
    await rag_documents.create_index(
        [("user_id", 1)],
        name="rag_documents_user_id",
    )
    await rag_documents.create_index(
        [("user_id", 1), ("normalized_filename", 1)],
        unique=True,
        name="rag_documents_user_filename_unique",
    )
    await rag_documents.create_index(
        [("user_id", 1), ("doc_id", 1)],
        unique=True,
        name="rag_documents_user_doc_unique",
    )

    # 7. Imports collection indexes
    imports = database[IMPORTS]
    await imports.create_index(
        [("user_id", 1)],
        name="imports_user_id",
    )
    await imports.create_index(
        [("user_id", 1), ("raw_file_hash", 1)],
        name="imports_user_raw_hash",
    )
    await imports.create_index(
        [("user_id", 1), ("normalized_content_hash", 1)],
        name="imports_user_norm_hash",
    )

    # 8. Import Staging collection indexes
    staging = database[IMPORT_STAGING]
    await staging.create_index(
        [("created_at", 1)],
        expireAfterSeconds=get_settings().import_staging_ttl_seconds,
        name="import_staging_ttl",
    )
    await staging.create_index(
        [("user_id", 1), ("import_token", 1)],
        unique=True,
        name="import_staging_token",
    )
