from functools import lru_cache
from urllib.parse import (
    quote_plus,  # Encodes special characters in username/password for URL use
)

from pydantic import SecretStr
from pymongo import AsyncMongoClient

from app.core.config import get_settings


@lru_cache
def get_client() -> AsyncMongoClient:
    settings = get_settings()
    raw_password = (
        settings.mongo_password.get_secret_value()
        if isinstance(settings.mongo_password, SecretStr)
        else (settings.mongo_password or "")
    )
    if not (settings.mongo_user and raw_password and settings.mongo_cluster):
        raise RuntimeError("MONGO_USER, MONGO_PASSWORD and MONGO_CLUSTER must be set")

    username = quote_plus(settings.mongo_user)
    password = quote_plus(raw_password)
    mongodb_url = (
        f"mongodb+srv://{username}:{password}@{settings.mongo_cluster}/"
        "?retryWrites=true&w=majority"
    )
    return AsyncMongoClient(mongodb_url)


@lru_cache
def get_database():
    return get_client()[get_settings().database_name]


async def close_database() -> None:
    client = get_client()
    await client.close()
    get_database.cache_clear()
    get_client.cache_clear()
