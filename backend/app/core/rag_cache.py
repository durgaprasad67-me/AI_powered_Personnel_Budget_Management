from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import re
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from typing import Any

from redis.asyncio import Redis
from redis.asyncio import from_url as redis_from_url
from redis.exceptions import AuthenticationError

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_IST = timezone(timedelta(hours=5, minutes=30))
_SEMANTIC_THRESHOLD: float = 0.95
_MAX_SEMANTIC_ENTRIES: int = 30

_CURRENCY_SYMBOL_MAP: dict[str, str] = {
    "₹": "inr",
    "$": "usd",
    "€": "eur",
    "£": "gbp",
}
_CURRENCY_WORD_MAP: dict[str, str] = {
    "rs": "inr",
    "inr": "inr",
    "rupee": "inr",
    "rupees": "inr",
    "usd": "usd",
    "dollar": "usd",
    "dollars": "usd",
    "eur": "eur",
    "euro": "eur",
    "euros": "eur",
    "gbp": "gbp",
    "pound": "gbp",
    "pounds": "gbp",
}
_TIME_TOKEN_MAP: dict[str, str] = {
    "today": "today",
    "yesterday": "yesterday",
    "tomorrow": "tomorrow",
    "this": "this",
    "last": "last",
    "next": "next",
    "current": "current",
    "previous": "previous",
    "week": "week",
    "weeks": "week",
    "month": "month",
    "months": "month",
    "year": "year",
    "years": "year",
    "quarter": "quarter",
    "q1": "q1",
    "q2": "q2",
    "q3": "q3",
    "q4": "q4",
    "jan": "january",
    "january": "january",
    "feb": "february",
    "february": "february",
    "mar": "march",
    "march": "march",
    "apr": "april",
    "april": "april",
    "may": "may",
    "jun": "june",
    "june": "june",
    "jul": "july",
    "july": "july",
    "aug": "august",
    "august": "august",
    "sep": "september",
    "sept": "september",
    "september": "september",
    "oct": "october",
    "october": "october",
    "nov": "november",
    "november": "november",
    "dec": "december",
    "december": "december",
}
_POLARITY_MAP: dict[str, str] = {
    "first": "first",
    "earliest": "first",
    "oldest": "first",
    "last": "last",
    "latest": "last",
    "recent": "last",
    "most": "most",
    "highest": "most",
    "top": "most",
    "largest": "most",
    "biggest": "most",
    "max": "most",
    "maximum": "most",
    "least": "least",
    "lowest": "least",
    "smallest": "least",
    "min": "least",
    "minimum": "least",
    "income": "inflow",
    "earned": "inflow",
    "salary": "inflow",
    "credit": "inflow",
    "credited": "inflow",
    "inflow": "inflow",
    "expense": "outflow",
    "expenses": "outflow",
    "spend": "outflow",
    "spent": "outflow",
    "spending": "outflow",
    "paid": "outflow",
    "debit": "outflow",
    "debited": "outflow",
    "outflow": "outflow",
    "budget": "budget",
    "budgets": "budget",
    "goal": "goal",
    "goals": "goal",
    "saving": "goal",
    "savings": "goal",
    "investment": "investment",
    "investments": "investment",
    "invest": "investment",
    "invested": "investment",
    "sip": "investment",
    "loan": "loan",
    "loans": "loan",
    "emi": "loan",
    "debt": "loan",
}
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_THOUSANDS_COMMA_RE = re.compile(r"(?<=\d),(?=\d)")

_redis_client: Redis | None = None
_circuit_open_until: float = 0.0
_CIRCUIT_COOLDOWN_SECONDS: float = 15.0
_init_locks: dict[int, asyncio.Lock] = {}


def get_redis_client() -> Redis | None:
    """Return the active async Redis client, or None when cache is disabled/unavailable."""
    return _redis_client


def _is_circuit_open() -> bool:
    return time.monotonic() < _circuit_open_until


def _trip_circuit(exc: Exception) -> None:
    global _circuit_open_until
    if isinstance(
        exc, (AuthenticationError, ConnectionError, TimeoutError, OSError)
    ) or (
        "connection" in type(exc).__name__.lower()
        or "timeout" in type(exc).__name__.lower()
    ):
        _circuit_open_until = time.monotonic() + _CIRCUIT_COOLDOWN_SECONDS


async def init_redis() -> Redis | None:
    """Initialize the optional async Redis client with 1s timeouts and ping check."""
    global _redis_client, _circuit_open_until
    settings = get_settings()

    if not settings.redis_enabled:
        logger.info("Redis RAG cache disabled (REDIS_ENABLED=false).")
        _redis_client = None
        _circuit_open_until = 0.0
        return None

    raw_url = (
        settings.redis_url.get_secret_value().strip() if settings.redis_url else ""
    )
    if not raw_url:
        logger.warning(
            "REDIS_ENABLED is true but REDIS_URL is missing; continuing without Redis cache."
        )
        _redis_client = None
        return None

    client: Redis | None = None
    try:
        timeout_seconds = 3.0 if raw_url.lower().startswith("rediss://") else 1.0
        client = redis_from_url(
            raw_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=timeout_seconds,
            socket_timeout=timeout_seconds,
            health_check_interval=30,
        )
        await client.ping()
        _redis_client = client
        _circuit_open_until = 0.0
        logger.info("Redis RAG cache connected successfully.")
        return client
    except Exception as exc:
        logger.warning(
            "Redis unavailable (%s); continuing without Redis cache.",
            type(exc).__name__,
        )
        if client is not None:
            try:
                await client.aclose()
            except Exception:
                pass
        _redis_client = None
        _circuit_open_until = time.monotonic() + _CIRCUIT_COOLDOWN_SECONDS
        return None


async def close_redis() -> None:
    """Close the active Redis client gracefully if initialized."""
    global _redis_client, _circuit_open_until
    client = _redis_client
    _redis_client = None
    _circuit_open_until = 0.0
    if client is None:
        return
    try:
        await client.aclose()
    except Exception as exc:
        logger.warning("Error while closing Redis client (%s).", type(exc).__name__)


async def _ensure_client() -> Redis | None:
    """Return active Redis client, or lazily reconnect after cooldown when enabled."""
    if _is_circuit_open():
        return None
    if _redis_client is not None:
        return _redis_client
    if not get_settings().redis_enabled:
        return None
    loop_id = id(asyncio.get_running_loop())
    lock = _init_locks.get(loop_id)
    if lock is None:
        lock = asyncio.Lock()
        _init_locks[loop_id] = lock
    async with lock:
        if _is_circuit_open():
            return None
        if _redis_client is not None:
            return _redis_client
        return await init_redis()


def normalize_question(question: str) -> str:
    """Normalize question case/spacing while preserving decimals, currency, emojis, and Indic marks."""
    lowered = unicodedata.normalize("NFC", (question or "").strip().lower())
    if not lowered:
        return ""
    cleaned: list[str] = []
    length = len(lowered)
    for idx, ch in enumerate(lowered):
        if ch in ("'", "\u2019"):
            continue
        if (
            ch == "."
            and 0 < idx < length - 1
            and lowered[idx - 1].isdigit()
            and lowered[idx + 1].isdigit()
        ):
            cleaned.append(ch)
            continue
        if ch.isspace():
            cleaned.append(" ")
            continue
        cat = unicodedata.category(ch)
        if cat[0] in ("L", "N", "M") or cat in ("Sc", "So"):
            cleaned.append(ch)
        else:
            cleaned.append(" ")
    normalized = " ".join("".join(cleaned).split())
    return normalized if normalized else " ".join(lowered.split())


def _hash_question_payload(
    question: str,
    *,
    k: int | None = None,
    source_type: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    mode: str | None = None,
    include_recommendations: bool | None = None,
) -> str:
    normalized = normalize_question(question)
    is_insights = mode == "insights"
    if (
        k is None
        and source_type is None
        and start_date is None
        and end_date is None
        and not is_insights
    ):
        payload = normalized
    else:
        payload_data: dict[str, Any] = {
            "q": normalized,
            "k": k,
            "source_type": source_type,
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
        }
        if is_insights:
            payload_data["mode"] = "insights"
            payload_data["rec"] = bool(include_recommendations)
        payload = json.dumps(
            payload_data,
            sort_keys=True,
            separators=(",", ":"),
        )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def _canonical_number(token: str) -> str:
    if "." in token:
        trimmed = token.rstrip("0").rstrip(".")
        return trimmed or "0"
    return token.lstrip("0") or "0"


def _extract_semantic_signature(question: str) -> dict[str, list[str]]:
    """Extract finance-critical invariants (numbers, currencies, time, polarity)."""
    lowered = unicodedata.normalize("NFKC", question or "").lower()
    compact_nums = _THOUSANDS_COMMA_RE.sub("", lowered)
    numbers = sorted({_canonical_number(m) for m in _NUMBER_RE.findall(compact_nums)})

    currencies: set[str] = set()
    for sym, code in _CURRENCY_SYMBOL_MAP.items():
        if sym in lowered:
            currencies.add(code)

    normalized = normalize_question(question)
    tokens = normalized.split()
    time_tokens: set[str] = set()
    polarity_tokens: set[str] = set()
    for tok in tokens:
        if tok in _CURRENCY_WORD_MAP:
            currencies.add(_CURRENCY_WORD_MAP[tok])
        if tok in _TIME_TOKEN_MAP:
            time_tokens.add(_TIME_TOKEN_MAP[tok])
        if tok in _POLARITY_MAP:
            polarity_tokens.add(_POLARITY_MAP[tok])

    return {
        "numbers": numbers,
        "currencies": sorted(currencies),
        "time": sorted(time_tokens),
        "polarity": sorted(polarity_tokens),
    }


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if not vec_a or len(vec_a) != len(vec_b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b):
        fa = float(a)
        fb = float(b)
        dot += fa * fb
        norm_a += fa * fa
        norm_b += fb * fb
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


def _semantic_index_key(
    user_id: str,
    data_version: str = "0",
    *,
    day: date | None = None,
    k: int | None = None,
    source_type: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    mode: str | None = None,
    include_recommendations: bool | None = None,
) -> str:
    clean_uid = (user_id or "").strip()
    today_str = (day or datetime.now(_IST).date()).isoformat()
    scope_data: dict[str, Any] = {
        "k": k,
        "source_type": source_type,
        "start_date": start_date.isoformat() if start_date else None,
        "end_date": end_date.isoformat() if end_date else None,
        "mode": "insights" if mode == "insights" else None,
        "rec": bool(include_recommendations) if mode == "insights" else None,
    }
    scope_digest = hashlib.sha256(
        json.dumps(scope_data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:16]
    return f"rag_sem:{clean_uid}:v{data_version}:{today_str}:{scope_digest}"


def build_rag_cache_key(
    user_id: str,
    question: str,
    data_version: str = "0",
    *,
    day: date | None = None,
    k: int | None = None,
    source_type: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    mode: str | None = None,
    include_recommendations: bool | None = None,
) -> str:
    """Construct the scoped Redis cache key for a user's normalized question."""
    clean_uid = (user_id or "").strip()
    today_str = (day or datetime.now(_IST).date()).isoformat()
    digest = _hash_question_payload(
        question,
        k=k,
        source_type=source_type,
        start_date=start_date,
        end_date=end_date,
        mode=mode,
        include_recommendations=include_recommendations,
    )
    return f"rag:{clean_uid}:v{data_version}:{today_str}:{digest}"


async def get_user_data_version(user_id: str) -> str:
    client = await _ensure_client()
    clean_uid = (user_id or "").strip()
    if client is None or not clean_uid:
        return "0"
    try:
        val = await client.get(f"ver:{clean_uid}")
        return str(val) if val is not None else "0"
    except Exception as exc:
        _trip_circuit(exc)
        logger.warning(
            "Redis read data version failed (%s); using default version.",
            type(exc).__name__,
        )
        return "0"


async def make_key(
    user_id: str,
    question: str,
    *,
    data_version: str | None = None,
    k: int | None = None,
    source_type: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    mode: str | None = None,
    include_recommendations: bool | None = None,
) -> str:
    """Return `rag:{user_id}:v{data_version}:{YYYY-MM-DD}:{sha256[:32]}` reading `ver:{user_id}`."""
    version = (
        data_version
        if data_version is not None
        else await get_user_data_version(user_id)
    )
    return build_rag_cache_key(
        user_id,
        question,
        version,
        k=k,
        source_type=source_type,
        start_date=start_date,
        end_date=end_date,
        mode=mode,
        include_recommendations=include_recommendations,
    )


async def get_cached_answer(
    user_id: str,
    question: str,
    *,
    k: int | None = None,
    source_type: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    mode: str | None = None,
    include_recommendations: bool | None = None,
) -> dict[str, Any] | None:
    """Fetch cached RAG payload for `(user_id, question)`, failing open as None."""
    client = await _ensure_client()
    clean_uid = (user_id or "").strip()
    if client is None or not clean_uid:
        return None
    try:
        key = await make_key(
            clean_uid,
            question,
            k=k,
            source_type=source_type,
            start_date=start_date,
            end_date=end_date,
            mode=mode,
            include_recommendations=include_recommendations,
        )
        if _is_circuit_open():
            return None
        raw = await client.get(key)
        if not raw:
            return None
        parsed = json.loads(raw)
        if not isinstance(parsed, dict) or not parsed.get("answer"):
            return None
        return parsed
    except Exception as exc:
        _trip_circuit(exc)
        logger.warning("Redis cache get failed open (%s).", type(exc).__name__)
        return None


async def get_semantic_cached_answer(
    user_id: str,
    question: str,
    query_vector: list[float],
    *,
    k: int | None = None,
    source_type: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    mode: str | None = None,
    include_recommendations: bool | None = None,
    threshold: float = _SEMANTIC_THRESHOLD,
) -> tuple[dict[str, Any], float] | None:
    """Find a semantically equivalent cached payload for `(user_id, query_vector)`."""
    client = await _ensure_client()
    clean_uid = (user_id or "").strip()
    if client is None or not clean_uid or not query_vector:
        return None
    try:
        version = await get_user_data_version(clean_uid)
        sem_key = _semantic_index_key(
            clean_uid,
            version,
            k=k,
            source_type=source_type,
            start_date=start_date,
            end_date=end_date,
            mode=mode,
            include_recommendations=include_recommendations,
        )
        if _is_circuit_open():
            return None
        raw_index = await client.get(sem_key)
        if not raw_index:
            return None
        entries = json.loads(raw_index)
        if not isinstance(entries, list):
            return None

        target_sig = _extract_semantic_signature(question)
        candidates: list[tuple[float, str]] = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if entry.get("sig") != target_sig:
                continue
            vec = entry.get("vec")
            target_key = entry.get("key")
            if not isinstance(vec, list) or not isinstance(target_key, str):
                continue
            score = _cosine_similarity(query_vector, vec)
            if score >= threshold:
                candidates.append((score, target_key))

        if not candidates:
            return None

        candidates.sort(key=lambda item: item[0], reverse=True)
        for score, target_key in candidates:
            raw_payload = await client.get(target_key)
            if not raw_payload:
                continue
            parsed = json.loads(raw_payload)
            if isinstance(parsed, dict) and parsed.get("answer"):
                return parsed, score
        return None
    except Exception as exc:
        _trip_circuit(exc)
        logger.warning(
            "Redis semantic cache lookup failed open (%s).", type(exc).__name__
        )
        return None


async def set_cached_answer(
    user_id: str,
    question: str,
    *,
    answer: str,
    sources: list[str],
    source_chunks: list[dict[str, Any]] | None = None,
    key_findings: list[str] | None = None,
    recommendations: list[dict[str, Any]] | None = None,
    limitations: list[str] | None = None,
    data_version: str | None = None,
    k: int | None = None,
    source_type: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    mode: str | None = None,
    include_recommendations: bool | None = None,
    query_vector: list[float] | None = None,
) -> None:
    """Store RAG answer payload in Redis with EX=CACHE_TTL_SECONDS, failing open."""
    client = await _ensure_client()
    clean_uid = (user_id or "").strip()
    if client is None or not clean_uid:
        return
    try:
        ttl = int(get_settings().cache_ttl_seconds)
        resolved_version = (
            data_version
            if data_version is not None
            else await get_user_data_version(clean_uid)
        )
        key = await make_key(
            clean_uid,
            question,
            data_version=resolved_version,
            k=k,
            source_type=source_type,
            start_date=start_date,
            end_date=end_date,
            mode=mode,
            include_recommendations=include_recommendations,
        )
        if _is_circuit_open():
            return
        payload: dict[str, Any] = {
            "answer": answer,
            "sources": list(sources),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if source_chunks is not None:
            payload["source_chunks"] = source_chunks
        if key_findings:
            payload["key_findings"] = list(key_findings)
        if recommendations:
            payload["recommendations"] = list(recommendations)
        if limitations:
            payload["limitations"] = list(limitations)
        await client.set(
            key,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            ex=ttl,
        )
        if query_vector:
            sem_key = _semantic_index_key(
                clean_uid,
                resolved_version,
                k=k,
                source_type=source_type,
                start_date=start_date,
                end_date=end_date,
                mode=mode,
                include_recommendations=include_recommendations,
            )
            raw_index = await client.get(sem_key)
            existing: list[dict[str, Any]] = []
            if raw_index:
                try:
                    parsed_idx = json.loads(raw_index)
                    if isinstance(parsed_idx, list):
                        existing = [
                            item
                            for item in parsed_idx
                            if isinstance(item, dict) and item.get("key") != key
                        ]
                except Exception:
                    existing = []
            existing.append(
                {
                    "key": key,
                    "sig": _extract_semantic_signature(question),
                    "vec": [round(float(x), 4) for x in query_vector],
                }
            )
            trimmed = existing[-_MAX_SEMANTIC_ENTRIES:]
            await client.set(
                sem_key,
                json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")),
                ex=ttl,
            )
    except Exception as exc:
        _trip_circuit(exc)
        logger.warning("Redis cache set failed open (%s).", type(exc).__name__)


async def invalidate_user_cache(user_id: str) -> None:
    """Bump a user's cache version via `INCR ver:{user_id}`, failing open."""
    client = await _ensure_client()
    clean_uid = (user_id or "").strip()
    if client is None or not clean_uid:
        return
    try:
        ver_key = f"ver:{clean_uid}"
        ver_ttl = max(int(get_settings().cache_ttl_seconds) * 24, 86400)
        if hasattr(client, "pipeline"):
            async with client.pipeline(transaction=False) as pipe:
                pipe.incr(ver_key)
                pipe.expire(ver_key, ver_ttl)
                await pipe.execute()
        else:
            await client.incr(ver_key)
            await client.expire(ver_key, ver_ttl)
    except Exception as exc:
        _trip_circuit(exc)
        logger.warning(
            "Redis cache invalidation failed open (%s).",
            type(exc).__name__,
        )


async def delete_user_cache(user_id: str) -> None:
    """Delete all `rag:{user_id}:*`, `rag_sem:{user_id}:*`, and `ver:{user_id}`, failing open."""
    client = await _ensure_client()
    clean_uid = (user_id or "").strip()
    if client is None or not clean_uid:
        return
    try:
        for pattern in (f"rag:{clean_uid}:*", f"rag_sem:{clean_uid}:*"):
            batch: list[str] = []
            async for key in client.scan_iter(match=pattern):
                batch.append(key)
                if len(batch) >= 100:
                    await client.delete(*batch)
                    batch.clear()
            if batch:
                await client.delete(*batch)
        await client.delete(f"ver:{clean_uid}")
    except Exception as exc:
        _trip_circuit(exc)
        logger.warning("Redis cache deletion failed open (%s).", type(exc).__name__)


async def get_cache_status() -> dict[str, bool]:
    """Return Redis cache enablement and connectivity status."""
    enabled = bool(get_settings().redis_enabled)
    if not enabled:
        return {"redis_enabled": False, "connected": False}
    client = await _ensure_client()
    if client is None:
        return {"redis_enabled": True, "connected": False}
    try:
        await client.ping()
        return {"redis_enabled": True, "connected": True}
    except Exception as exc:
        _trip_circuit(exc)
        return {"redis_enabled": True, "connected": False}


async def clear_all_cache() -> dict[str, Any]:
    """Delete all FinSight RAG cache keys (`rag:*`, `rag_sem:*`, `ver:*`), failing open."""
    enabled = bool(get_settings().redis_enabled)
    if not enabled:
        return {"redis_enabled": False, "connected": False, "keys_deleted": 0}
    client = await _ensure_client()
    if client is None:
        return {"redis_enabled": True, "connected": False, "keys_deleted": 0}
    deleted = 0
    try:
        for pattern in ("rag:*", "rag_sem:*", "ver:*"):
            batch: list[str] = []
            async for key in client.scan_iter(match=pattern):
                batch.append(key)
                if len(batch) >= 100:
                    await client.delete(*batch)
                    deleted += len(batch)
                    batch.clear()
            if batch:
                await client.delete(*batch)
                deleted += len(batch)
        return {"redis_enabled": True, "connected": True, "keys_deleted": deleted}
    except Exception as exc:
        _trip_circuit(exc)
        logger.warning("Redis global cache clear failed (%s).", type(exc).__name__)
        return {"redis_enabled": True, "connected": False, "keys_deleted": deleted}
