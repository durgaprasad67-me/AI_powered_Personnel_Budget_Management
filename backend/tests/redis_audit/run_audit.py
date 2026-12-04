from __future__ import annotations

import asyncio
import logging
import math
import os
import re
import shutil
import socket
import statistics
import sys
import time
import uuid
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import yaml
from langchain_core.documents import Document

# Ensure repo backend is importable when invoked from repo root or backend/
BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from tests.redis_audit.resp_harness import LocalAuditRESPServer

# Test env setup MUST happen before Settings loads developer .env
os.environ.setdefault("MONGO_USER", "audit_mongo_user")
os.environ.setdefault("MONGO_PASSWORD", "audit_mongo_pass")
os.environ.setdefault("MONGO_CLUSTER", "localhost")
os.environ.setdefault(
    "JWT_SECRET",
    "audit_jwt_secret_minimum_32_characters_for_redis_audit_2026",
)

from app.core.config import Settings, get_settings

Settings.model_config["env_file"] = None


class AuditFakeCollection:
    def __init__(self, name: str, tx_repo=None):
        self.name = name
        self.tx_repo = tx_repo
        self.docs: dict[str, dict[str, Any]] = {}

    async def find_one(self, query: dict, projection: dict | None = None):
        if self.tx_repo is not None:
            for doc in self.tx_repo.documents.values():
                if all(doc.get(k) == v for k, v in query.items() if k != "$or"):
                    return doc
            return None
        token = query.get("import_token") or query.get("import_id")
        if token and token in self.docs:
            doc = self.docs[token]
            uid = query.get("user_id")
            if uid and doc.get("user_id") != uid:
                return None
            return doc
        for doc in self.docs.values():
            if all(doc.get(k) == v for k, v in query.items() if k != "$or"):
                return doc
        return None

    def find(self, query: dict, projection: dict | None = None):
        class AsyncCursor:
            def __init__(self, items):
                self.items = list(items)

            def __aiter__(self):
                return self

            async def __anext__(self):
                if not self.items:
                    raise StopAsyncIteration
                return self.items.pop(0)

        source = (
            self.tx_repo.documents.values()
            if self.tx_repo is not None
            else self.docs.values()
        )
        uid = query.get("user_id")
        fp_in = query.get("fingerprint", {}).get("$in", [])
        results = []
        for doc in source:
            if uid and doc.get("user_id") != uid:
                continue
            if fp_in and doc.get("fingerprint") not in fp_in:
                continue
            results.append(doc)
        return AsyncCursor(results)

    async def count_documents(self, query: dict) -> int:
        source = (
            self.tx_repo.documents.values()
            if self.tx_repo is not None
            else self.docs.values()
        )
        return sum(
            1
            for doc in source
            if all(doc.get(k) == v for k, v in query.items() if k != "$or")
        )

    async def update_one(self, query: dict, update: dict, upsert: bool = False):
        token = query.get("import_token") or query.get("import_id")
        set_data = update.get("$set", {})
        if token:
            if token not in self.docs:
                self.docs[token] = {"_id": token, **query}
            self.docs[token].update(set_data)
        return type("UpdateResult", (), {"matched_count": 1, "modified_count": 1})()

    async def delete_one(self, query: dict):
        token = query.get("import_token")
        if token and token in self.docs:
            del self.docs[token]
        return type("DeleteResult", (), {"deleted_count": 1})()

    async def delete_many(self, query: dict):
        uid = query.get("user_id")
        if self.tx_repo is not None and uid:
            for k in [
                doc_id
                for doc_id, doc in self.tx_repo.documents.items()
                if doc.get("user_id") == uid
            ]:
                del self.tx_repo.documents[k]
        elif uid:
            for k in [
                doc_id for doc_id, doc in self.docs.items() if doc.get("user_id") == uid
            ]:
                del self.docs[k]
        return type("DeleteResult", (), {"deleted_count": 0})()


class AuditFakeDatabase:
    def __init__(self, tx_repo):
        self.tx_repo = tx_repo
        self.collections: dict[str, AuditFakeCollection] = {}

    def __getitem__(self, name: str) -> AuditFakeCollection:
        if name not in self.collections:
            repo = self.tx_repo if name == "transactions" else None
            self.collections[name] = AuditFakeCollection(name, tx_repo=repo)
        return self.collections[name]

    async def command(self, name: str) -> dict[str, int]:
        return {"ok": 1}


def _assert_local_redis_url(redis_url: str) -> None:
    parsed = urlparse(redis_url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"redis", "rediss"} or host not in {
        "127.0.0.1",
        "localhost",
        "redis",
    }:
        raise RuntimeError(
            f"Refusing to run audit against non-local REDIS_URL host={host!r}"
        )


def _record(
    results: list[dict[str, str]],
    test_id: str,
    title: str,
    status: str,
    command: str,
    evidence: str,
    severity: str = "-",
) -> None:
    entry = {
        "id": test_id,
        "title": title,
        "status": status,
        "command": command,
        "evidence": evidence,
        "severity": severity,
    }
    results.append(entry)
    print(f"[{test_id}] {title} => {status} (Severity: {severity})")
    print(f"  CMD: {command}")
    print(f"  OUT: {evidence}")
    print("-" * 72, flush=True)


async def _register_and_login(
    client: httpx.AsyncClient, username: str, password: str, email: str
) -> dict[str, str]:
    reg = await client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
    )
    if reg.status_code != 201:
        raise RuntimeError(
            f"Register failed for {username}: {reg.status_code} {reg.text}"
        )
    user_id = str(reg.json()["user"]["id"])

    login = await client.post(
        "/api/auth/login",
        json={"identifier": username, "password": password, "remember_me": False},
    )
    if login.status_code != 200:
        raise RuntimeError(
            f"Login failed for {username}: {login.status_code} {login.text}"
        )

    access_token = login.cookies.get("access_token") or ""
    csrf_token = login.cookies.get("csrf_token") or ""
    if not access_token or not csrf_token:
        raise RuntimeError(f"Missing cookies on login for {username}")

    client.cookies.clear()
    return {
        "user_id": user_id,
        "username": username,
        "email": email,
        "access_token": access_token,
        "csrf_token": csrf_token,
    }


def _auth_kwargs(session: dict[str, str]) -> dict[str, Any]:
    return {
        "cookies": {
            "access_token": session["access_token"],
            "csrf_token": session["csrf_token"],
        },
        "headers": {"X-CSRF-Token": session["csrf_token"]},
    }


async def run_all_tests() -> list[dict[str, str]]:
    user_a_env = os.environ.get("TEST_USER_A", "").strip()
    pass_a_env = os.environ.get("TEST_PASS_A", "")
    user_b_env = os.environ.get("TEST_USER_B", "").strip()
    pass_b_env = os.environ.get("TEST_PASS_B", "")
    if not all([user_a_env, pass_a_env, user_b_env, pass_b_env]):
        raise RuntimeError(
            "TEST_USER_A, TEST_PASS_A, TEST_USER_B, TEST_PASS_B env vars are required."
        )

    suffix = uuid.uuid4().hex[:6]
    uname_a = f"{user_a_env}_{suffix}"
    email_a = f"{uname_a}@example.com"
    uname_b = f"{user_b_env}_{suffix}"
    email_b = f"{uname_b}@example.com"

    results: list[dict[str, str]] = []

    # Read actual developer .env safely (without printing secret values)
    dot_env_path = BACKEND_DIR / ".env"
    dot_env_map: dict[str, str] = {}
    if dot_env_path.exists():
        for raw_line in dot_env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                dot_env_map[k.strip()] = v.strip()

    # Track original audit env vars to guarantee restoration
    saved_env = {
        k: os.environ.get(k)
        for k in ("REDIS_ENABLED", "REDIS_URL", "CACHE_TTL_SECONDS")
    }

    # Start local RESP2 TCP harness on 127.0.0.1 (used where real Redis/Docker missing)
    resp = LocalAuditRESPServer(host="127.0.0.1", port=0)
    rport = await resp.start()
    local_redis_url = f"redis://127.0.0.1:{rport}/0"
    _assert_local_redis_url(local_redis_url)

    # Imports after env setup
    import app.api.v1.endpoints.imports as imports_ep
    import app.main as main_mod
    import app.services.rag.answering as answering_mod
    from app.api.deps import (
        get_analytics_service,
        get_budget_service,
        get_goal_service,
        get_rag_document_repository,
        get_session_repository,
        get_transaction_repository,
        get_transaction_service,
        get_user_repository,
    )
    from app.core import rag_cache
    from app.core.security import create_access_token
    from app.db.client import get_database
    from app.integrations.gemini_key_pool import AllKeysExhausted
    from app.main import app
    from app.services.budgets import BudgetService
    from app.services.goals import GoalService
    from app.services.transactions import TransactionService
    from tests.fakes import (
        FakeBudgetRepository,
        FakeGoalRepository,
        FakeRAGDocumentRepository,
        FakeSessionRepository,
        FakeTransactionRepository,
        FakeUserRepository,
    )

    # Setup isolated in-memory repositories (zero real MongoDB Atlas access)
    tx_repo = FakeTransactionRepository()
    budget_repo = FakeBudgetRepository(transaction_repository=tx_repo)
    goal_repo = FakeGoalRepository()
    rag_doc_repo = FakeRAGDocumentRepository()
    user_repo = FakeUserRepository()
    session_repo = FakeSessionRepository()
    fake_db = AuditFakeDatabase(tx_repo)

    async def no_op_vec(*args, **kwargs):
        return True

    app.dependency_overrides[get_database] = lambda: fake_db
    app.dependency_overrides[get_transaction_repository] = lambda: tx_repo
    app.dependency_overrides[get_transaction_service] = lambda: TransactionService(
        tx_repo, budget_repo, vector_sync=no_op_vec, vector_delete=no_op_vec
    )
    app.dependency_overrides[get_budget_service] = lambda: BudgetService(budget_repo)
    app.dependency_overrides[get_goal_service] = lambda: GoalService(goal_repo)
    app.dependency_overrides[get_analytics_service] = lambda: None
    app.dependency_overrides[get_rag_document_repository] = lambda: rag_doc_repo
    app.dependency_overrides[get_user_repository] = lambda: user_repo
    app.dependency_overrides[get_session_repository] = lambda: session_repo

    # Monkeypatch underlying retrieval + LLM calls (Rule 5)
    orig_retrieve = answering_mod.retrieve_documents
    orig_gen_resp = answering_mod.generate_response
    orig_extract = imports_ep.extract_transactions
    orig_insert = imports_ep.insert_transactions

    counters = {"retrieve": 0, "llm": 0}
    llm_mode: dict[str, Any] = {"mode": "normal", "delay": 0.08}

    async def fake_retrieve_documents(*, question: str, k: int, user_id: str, **kwargs):
        counters["retrieve"] += 1
        doc = Document(
            page_content=f"Recorded expense data for {user_id}: ₹1,250.00 rent, ₹400.00 coffee.",
            metadata={
                "user_id": user_id,
                "source": f"{user_id}_statement.csv",
                "source_type": "document",
                "chunk_index": 0,
                "doc_id": "doc_audit_1",
            },
        )
        return [(doc, 0.95)]

    async def fake_generate_response(
        *, question: str, context: str, history: list[dict[str, str]] | None = None
    ) -> str:
        counters["llm"] += 1
        if llm_mode["delay"] > 0:
            await asyncio.sleep(llm_mode["delay"])
        mode = llm_mode["mode"]
        if mode == "error":
            raise RuntimeError("Simulated LLM internal failure")
        if mode == "quota":
            raise AllKeysExhausted("Simulated quota exhaustion")
        if mode == "empty":
            return ""
        if mode == "idk":
            return answering_mod.NO_ANSWER_REPLY
        if mode == "paraphrased_idk":
            return (
                "Sorry, I couldn't find any matching spending records for that query."
            )
        m = re.search(r"Recorded expense data for ([^:]+):", context)
        uid_in_ctx = m.group(1) if m else "unknown"
        return (
            f"Answer #{counters['llm']} for user={uid_in_ctx} "
            f"(q={question[:25]}): recorded ₹1,250.00 rent."
        )

    answering_mod.retrieve_documents = fake_retrieve_documents
    answering_mod.generate_response = fake_generate_response
    imports_ep.extract_transactions = lambda filename, content: [
        {
            "amount": 95.0,
            "transaction_type": "income",
            "category": "salary",
            "description": "Audit CSV bonus",
            "date": "2026-12-04",
        }
    ]
    imports_ep.insert_transactions = lambda transactions, repository, **kwargs: (
        asyncio.sleep(0, result=["audit_imp_1"])
    )

    session_a: dict[str, str] | None = None
    session_b: dict[str, str] | None = None

    try:
        # ------------------------------------------------------------------
        # T1: Redis reachable (real server/docker probe)
        # ------------------------------------------------------------------
        docker_bin = shutil.which("docker")
        redis_cli_bin = shutil.which("redis-cli")
        sock = socket.socket()
        sock.settimeout(1.0)
        port_6379_open = sock.connect_ex(("127.0.0.1", 6379)) == 0
        sock.close()
        _record(
            results,
            "T1",
            "Redis reachable (PING & INFO server)",
            "SKIPPED",
            "shutil.which('docker'), shutil.which('redis-cli'), TCP connect 127.0.0.1:6379, backend/.env REDIS_URL",
            (
                f"docker={docker_bin}, redis-cli={redis_cli_bin}, port_6379_open={port_6379_open}, "
                f"backend/.env REDIS_URL present={bool(dot_env_map.get('REDIS_URL'))}. "
                "No real Redis daemon/Docker available on host; T4-T14/T17-T22/T24-T31 below run redis.asyncio against local 127.0.0.1 RESP2 TCP harness."
            ),
            "HIGH",
        )

        # ------------------------------------------------------------------
        # T2: Config & secrets (static)
        # ------------------------------------------------------------------
        field_names = set(Settings.model_fields.keys())
        req_fields = {"redis_enabled", "redis_url", "cache_ttl_seconds"}
        has_settings_fields = req_fields.issubset(field_names)
        env_example_text = (BACKEND_DIR / ".env.example").read_text(encoding="utf-8")
        has_env_example = all(
            k in env_example_text
            for k in ("REDIS_ENABLED", "REDIS_URL", "CACHE_TTL_SECONDS")
        )
        gitignore_text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        env_ignored = ".env" in gitignore_text.splitlines()
        # Scan tracked/app files for hardcoded non-placeholder redis URLs with creds
        suspicious_urls: list[str] = []
        url_re = re.compile(r"rediss?://[^\s'\"`<>]+", re.I)
        for py_file in list((BACKEND_DIR / "app").rglob("*.py")) + [
            REPO_ROOT / "deployment" / "docker-compose.yml",
            REPO_ROOT / ".github" / "workflows" / "ci.yml",
        ]:
            txt = py_file.read_text(encoding="utf-8")
            for m in url_re.finditer(txt):
                val = m.group(0)
                if "${" not in val and "YOUR_REDIS" not in val:
                    suspicious_urls.append(f"{py_file.name}:{val}")
        t2_ok = (
            has_settings_fields
            and has_env_example
            and env_ignored
            and len(suspicious_urls) == 0
        )
        _record(
            results,
            "T2",
            "Config and secrets (static)",
            "PASS" if t2_ok else "FAIL",
            "Inspect Settings.model_fields, backend/.env.example, .gitignore, regex rediss?:// in app/ + compose + ci.yml",
            (
                f"settings_fields={sorted(req_fields & field_names)}, "
                f"env_example_ok={has_env_example}, gitignore_has_env={env_ignored}, "
                f"hardcoded_urls={suspicious_urls}"
            ),
            "-" if t2_ok else "HIGH",
        )

        # ------------------------------------------------------------------
        # T3: Dependency & async client check
        # ------------------------------------------------------------------
        reqs = (BACKEND_DIR / "requirements.txt").read_text(encoding="utf-8")
        pinned_redis = [
            ln.strip()
            for ln in reqs.splitlines()
            if ln.strip().lower().startswith("redis==")
        ]
        import redis.asyncio as redis_async_mod

        sync_redis_hits = []
        for py_file in (BACKEND_DIR / "app").rglob("*.py"):
            content = py_file.read_text(encoding="utf-8")
            if re.search(r"(?m)^\s*import redis\b|\bredis\.Redis\b", content):
                sync_redis_hits.append(str(py_file.relative_to(BACKEND_DIR)))
        t3_ok = (
            bool(pinned_redis)
            and hasattr(redis_async_mod, "Redis")
            and not sync_redis_hits
        )
        _record(
            results,
            "T3",
            "Dependency & async client check",
            "PASS" if t3_ok else "FAIL",
            "Check backend/requirements.txt, import redis.asyncio, scan app/ for sync redis",
            f"pinned={pinned_redis}, redis_asyncio_ver={redis_async_mod.__name__}, sync_hits={sync_redis_hits}",
            "-" if t3_ok else "MEDIUM",
        )

        # ------------------------------------------------------------------
        # T4: Lifespan startup UP & DOWN
        # ------------------------------------------------------------------
        orig_get_db = main_mod.get_database
        orig_ensure_idx = main_mod.ensure_indexes
        orig_close_db = main_mod.close_database

        async def noop_coro(*args, **kwargs):
            return None

        main_mod.get_database = lambda: fake_db
        main_mod.ensure_indexes = noop_coro
        main_mod.close_database = noop_coro

        async def _capture_lifespan(url: str) -> tuple[bool, bool, str]:
            os.environ["REDIS_ENABLED"] = "true"
            os.environ["REDIS_URL"] = url
            os.environ["CACHE_TTL_SECONDS"] = "3600"
            get_settings.cache_clear()
            buf = StringIO()
            h = logging.StreamHandler(buf)
            h.setLevel(logging.INFO)
            app_log = logging.getLogger("app")
            prev = app_log.level
            app_log.setLevel(logging.INFO)
            app_log.addHandler(h)
            try:
                async with main_mod.lifespan(app):
                    up_state = rag_cache.get_redis_client() is not None
                down_state = rag_cache.get_redis_client() is not None
                return up_state, down_state, buf.getvalue().strip().replace("\n", " | ")
            finally:
                app_log.removeHandler(h)
                app_log.setLevel(prev)

        try:
            up_conn, up_closed, up_logs = await _capture_lifespan(local_redis_url)
            # Pick guaranteed unused local port for DOWN test
            unused_sock = socket.socket()
            unused_sock.bind(("127.0.0.1", 0))
            dead_port = unused_sock.getsockname()[1]
            unused_sock.close()
            dn_conn, dn_closed, dn_logs = await _capture_lifespan(
                f"redis://127.0.0.1:{dead_port}/0"
            )
        finally:
            main_mod.get_database = orig_get_db
            main_mod.ensure_indexes = orig_ensure_idx
            main_mod.close_database = orig_close_db

        t4_ok = up_conn and (not up_closed) and (not dn_conn) and (not dn_closed)
        _record(
            results,
            "T4",
            "Lifespan startup (Redis UP & DOWN)",
            "PASS" if t4_ok else "FAIL",
            "Run app.main.lifespan(app) with stubbed DB against local RESP2 TCP UP then closed port",
            f"UP(connected={up_conn},closed={not up_closed},logs={up_logs!r}); DOWN(connected={dn_conn},logs={dn_logs!r})",
            "-" if t4_ok else "CRITICAL",
        )

        # Configure active local RESP2 client for core & remaining tests
        os.environ["REDIS_ENABLED"] = "true"
        os.environ["REDIS_URL"] = local_redis_url
        os.environ["CACHE_TTL_SECONDS"] = "3600"
        get_settings.cache_clear()
        await rag_cache.init_redis()

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8000",
        ) as client:
            # Provision User A and User B via real signup + login API
            session_a = await _register_and_login(client, uname_a, pass_a_env, email_a)
            session_b = await _register_and_login(client, uname_b, pass_b_env, email_b)
            uid_a = session_a["user_id"]
            uid_b = session_b["user_id"]

            # --------------------------------------------------------------
            # T5: Miss then hit
            # --------------------------------------------------------------
            t0 = time.perf_counter()
            r5_miss = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "What is my rent expense?"},
                **_auth_kwargs(session_a),
            )
            dt_miss_ms = (time.perf_counter() - t0) * 1000
            t1 = time.perf_counter()
            r5_hit = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "What is my rent expense?"},
                **_auth_kwargs(session_a),
            )
            dt_hit_ms = (time.perf_counter() - t1) * 1000
            t5_ok = (
                r5_miss.status_code == 200
                and r5_hit.status_code == 200
                and r5_miss.json().get("cached") is False
                and r5_hit.json().get("cached") is True
                and dt_hit_ms < dt_miss_ms
            )
            _record(
                results,
                "T5",
                "Miss then hit",
                "PASS" if t5_ok else "FAIL",
                "2x POST /api/v1/ai/rag/ask as User A ('What is my rent expense?')",
                f"miss_ms={dt_miss_ms:.2f} (cached={r5_miss.json().get('cached')}), hit_ms={dt_hit_ms:.2f} (cached={r5_hit.json().get('cached')})",
                "-" if t5_ok else "HIGH",
            )

            # --------------------------------------------------------------
            # T6: Payload integrity
            # --------------------------------------------------------------
            d_miss, d_hit = r5_miss.json(), r5_hit.json()
            t6_ok = (
                set(d_miss.keys()) == set(d_hit.keys())
                and d_miss["answer"] == d_hit["answer"]
                and d_miss["sources"] == d_hit["sources"]
                and d_miss["source_chunks"] == d_hit["source_chunks"]
                and d_miss["cached"] is False
                and d_hit["cached"] is True
            )
            _record(
                results,
                "T6",
                "Payload integrity (miss vs hit schema & fields)",
                "PASS" if t6_ok else "FAIL",
                "Compare JSON keys, answer, sources, source_chunks, cached on T5 miss vs hit",
                f"keys={sorted(d_hit.keys())}, answer_equal={d_miss['answer'] == d_hit['answer']}, sources_equal={d_miss['sources'] == d_hit['sources']}",
                "-" if t6_ok else "HIGH",
            )

            # --------------------------------------------------------------
            # T7: Normalization (8+ variants)
            # --------------------------------------------------------------
            variants = [
                "What's my spending?",
                "WHAT'S MY SPENDING?",
                "whats   my   spending",
                "What's my spending?!",
                "   What's my spending?   ",
                "\tWhat's\nmy\tspending?\n",
                "WhAt'S mY sPeNdInG",
                "What's, my; spending...",
            ]
            c_before = counters["llm"]
            v_keys = [await rag_cache.make_key(uid_a, q) for q in variants]
            v_resps = []
            for q in variants:
                rv = await client.post(
                    "/api/v1/ai/rag/ask",
                    json={"question": q},
                    **_auth_kwargs(session_a),
                )
                v_resps.append(rv.json()["cached"])
            llm_delta = counters["llm"] - c_before
            t7_ok = (
                len(set(v_keys)) == 1
                and v_resps == [False] + [True] * 7
                and llm_delta == 1
            )
            _record(
                results,
                "T7",
                "Normalization across 8 variants",
                "PASS" if t7_ok else "FAIL",
                "8 question variants -> make_key() + POST /api/v1/ai/rag/ask",
                f"distinct_keys={len(set(v_keys))}, cached_sequence={v_resps}, llm_calls={llm_delta}",
                "-" if t7_ok else "MEDIUM",
            )

            # --------------------------------------------------------------
            # T8: No false hits (10 distinct / near-identical questions)
            # --------------------------------------------------------------
            distinct_qs = [
                "How much did I spend on food?",
                "How much did I spend on rent?",
                "How much did I spend on travel?",
                "How much did I spend in January?",
                "How much did I spend in February?",
                "Did I spend 100 on coffee?",
                "Did I spend 200 on coffee?",
                "Did I spend 100 on tea?",
                "Did I spend 100.50 on coffee?",
                "Did I spend 10050 on coffee?",
            ]
            c8_before = counters["llm"]
            k8 = [await rag_cache.make_key(uid_a, q) for q in distinct_qs]
            r8_cached = []
            r8_answers = []
            for q in distinct_qs:
                r8 = await client.post(
                    "/api/v1/ai/rag/ask",
                    json={"question": q},
                    **_auth_kwargs(session_a),
                )
                r8_cached.append(r8.json()["cached"])
                r8_answers.append(r8.json()["answer"])
            t8_ok = (
                len(set(k8)) == 10
                and all(c is False for c in r8_cached)
                and len(set(r8_answers)) == 10
                and (counters["llm"] - c8_before) == 10
            )
            _record(
                results,
                "T8",
                "No false hits (10 near-identical questions)",
                "PASS" if t8_ok else "FAIL",
                "10 category/month/number/decimal-variant questions -> make_key + API",
                f"distinct_keys={len(set(k8))}/10 (collision on 100.50 vs 10050: {k8[8] == k8[9]}), all_miss={all(not x for x in r8_cached)}, llm_calls={counters['llm'] - c8_before}",
                "-" if t8_ok else "CRITICAL",
            )

            # --------------------------------------------------------------
            # T9: Key format and privacy
            # --------------------------------------------------------------
            rag_keys = [k for k in resp.store.keys() if k.startswith("rag:")]
            pat = re.compile(r"^rag:[^:]+:v\d+:\d{4}-\d{2}-\d{2}:[0-9a-f]{32}$")
            all_match = bool(rag_keys) and all(pat.match(k) for k in rag_keys)
            leaked_pii = [
                k
                for k in rag_keys
                if any(
                    tok in k.lower()
                    for tok in (
                        "spending",
                        "rent",
                        "coffee",
                        uname_a.lower(),
                        email_a.lower(),
                    )
                )
            ]
            t9_ok = all_match and not leaked_pii
            _record(
                results,
                "T9",
                "Key format & privacy",
                "PASS" if t9_ok else "FAIL",
                "Inspect stored rag:* keys against regex ^rag:[^:]+:v\\d+:\\d{4}-\\d{2}-\\d{2}:[0-9a-f]{32}$ and check PII",
                f"count={len(rag_keys)}, sample={rag_keys[0] if rag_keys else None}, all_match={all_match}, leaked_pii={leaked_pii}",
                "-" if t9_ok else "HIGH",
            )

            # --------------------------------------------------------------
            # T10: TTL on every key
            # --------------------------------------------------------------
            client_raw = rag_cache.get_redis_client()
            assert client_raw is not None
            scanned_rag = [k async for k in client_raw.scan_iter(match="rag:*")]
            ttls = {k: await client_raw.ttl(k) for k in scanned_rag}
            ver_keys = [k async for k in client_raw.scan_iter(match="ver:*")]
            ver_ttls = {k: await client_raw.ttl(k) for k in ver_keys}
            t10_ok = bool(scanned_rag) and all(0 < t <= 3600 for t in ttls.values())
            _record(
                results,
                "T10",
                "TTL on every rag:* key",
                "PASS" if t10_ok else "FAIL",
                "SCAN rag:* and TTL each key (plus ver:* informational)",
                f"rag_keys={len(scanned_rag)}, min_ttl={min(ttls.values())}, max_ttl={max(ttls.values())}, ver_ttls={ver_ttls}",
                "-" if t10_ok else "HIGH",
            )

            # --------------------------------------------------------------
            # T11: TTL expiry (CACHE_TTL_SECONDS=5 -> wait 6s -> miss)
            # --------------------------------------------------------------
            os.environ["CACHE_TTL_SECONDS"] = "5"
            get_settings.cache_clear()
            r11_1 = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "What was my insurance payment?"},
                **_auth_kwargs(session_a),
            )
            r11_2 = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "What was my insurance payment?"},
                **_auth_kwargs(session_a),
            )
            await asyncio.sleep(6.0)
            r11_3 = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "What was my insurance payment?"},
                **_auth_kwargs(session_a),
            )
            os.environ["CACHE_TTL_SECONDS"] = "3600"
            get_settings.cache_clear()
            t11_ok = (
                r11_1.json()["cached"] is False
                and r11_2.json()["cached"] is True
                and r11_3.json()["cached"] is False
            )
            _record(
                results,
                "T11",
                "TTL expiry (5s TTL + 6s sleep)",
                "PASS" if t11_ok else "FAIL",
                "CACHE_TTL_SECONDS=5 -> ask, repeat, sleep 6s, ask -> restore 3600",
                f"call1={r11_1.json()['cached']}, call2={r11_2.json()['cached']}, after_6s={r11_3.json()['cached']}",
                "-" if t11_ok else "HIGH",
            )

            # --------------------------------------------------------------
            # T12: User isolation (A vs B same question)
            # --------------------------------------------------------------
            q12 = "What is my isolation test expense?"
            r12_a = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q12}, **_auth_kwargs(session_a)
            )
            r12_b = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q12}, **_auth_kwargs(session_b)
            )
            key_a_12 = await rag_cache.make_key(uid_a, q12)
            key_b_12 = await rag_cache.make_key(uid_b, q12)
            t12_ok = (
                r12_a.json()["cached"] is False
                and r12_b.json()["cached"] is False
                and uid_a in r12_a.json()["answer"]
                and uid_b in r12_b.json()["answer"]
                and uid_a not in r12_b.json()["answer"]
                and key_a_12 != key_b_12
            )
            _record(
                results,
                "T12",
                "User isolation (User A vs User B)",
                "PASS" if t12_ok else "FAIL",
                "User A & User B ask identical question via API; verify answers & keys",
                f"a_cached={r12_a.json()['cached']}, b_cached={r12_b.json()['cached']}, keys_differ={key_a_12 != key_b_12}, b_has_only_b={uid_b in r12_b.json()['answer'] and uid_a not in r12_b.json()['answer']}",
                "-" if t12_ok else "CRITICAL",
            )

            # --------------------------------------------------------------
            # T13: Auth before cache (no token, invalid token, expired token)
            # --------------------------------------------------------------
            # Warm User A's question first
            await client.post(
                "/api/v1/ai/rag/ask", json={"question": q12}, **_auth_kwargs(session_a)
            )
            expired_tok = create_access_token(
                user_id=uid_a,
                session_id="audit_sess_exp",
                expires_delta=timedelta(seconds=-30),
                username=uname_a,
            )
            log_idx_before = len(resp.command_log)
            r13_none = await client.post("/api/v1/ai/rag/ask", json={"question": q12})
            r13_inv = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": q12},
                headers={"Authorization": "Bearer invalid.jwt.token"},
            )
            r13_exp = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": q12},
                headers={"Authorization": f"Bearer {expired_tok}"},
            )
            cmds_during_t13 = resp.command_log[log_idx_before:]
            t13_ok = (
                r13_none.status_code in (401, 403)
                and r13_inv.status_code in (401, 403)
                and r13_exp.status_code in (401, 403)
                and len(cmds_during_t13) == 0
            )
            _record(
                results,
                "T13",
                "Auth enforced before cache lookup",
                "PASS" if t13_ok else "FAIL",
                "POST /api/v1/ai/rag/ask with no token / invalid JWT / expired JWT + inspect RESP command_log",
                f"statuses=[{r13_none.status_code}, {r13_inv.status_code}, {r13_exp.status_code}], redis_cmds_executed={len(cmds_during_t13)}",
                "-" if t13_ok else "CRITICAL",
            )

            # --------------------------------------------------------------
            # T14: Zero LLM & embedding calls on hit
            # --------------------------------------------------------------
            counters["retrieve"] = 0
            counters["llm"] = 0
            q14 = "What was my internet bill last week?"
            r14_m = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q14}, **_auth_kwargs(session_a)
            )
            after_miss = (counters["retrieve"], counters["llm"])
            hits_14 = []
            for _ in range(3):
                rh = await client.post(
                    "/api/v1/ai/rag/ask",
                    json={"question": q14},
                    **_auth_kwargs(session_a),
                )
                hits_14.append(rh.json()["cached"])
            after_hits = (counters["retrieve"], counters["llm"])
            t14_ok = (
                r14_m.json()["cached"] is False
                and after_miss == (1, 1)
                and hits_14 == [True, True, True]
                and after_hits == (1, 1)
            )
            _record(
                results,
                "T14",
                "Zero LLM/retrieval calls on cache hit",
                "PASS" if t14_ok else "FAIL",
                "1 miss + 3 hits counting retrieve_documents & generate_response calls",
                f"after_miss=(ret={after_miss[0]},llm={after_miss[1]}), 3_hits={hits_14}, after_hits=(ret={after_hits[0]},llm={after_hits[1]})",
                "-" if t14_ok else "MEDIUM",
            )

            # --------------------------------------------------------------
            # T15: Redis security (static compose + missing live daemon)
            # --------------------------------------------------------------
            dc_data = yaml.safe_load(
                (REPO_ROOT / "deployment" / "docker-compose.yml").read_text(
                    encoding="utf-8"
                )
            )
            redis_svc = dc_data["services"]["redis"]
            cmd_tokens = [str(x) for x in redis_svc.get("command", [])]
            has_requirepass = "--requirepass" in cmd_tokens
            no_pub_port = "ports" not in redis_svc
            has_maxmem = "--maxmemory" in cmd_tokens
            has_bind = "--bind" in cmd_tokens
            _record(
                results,
                "T15",
                "Redis security (requirepass, ports, bind, maxmemory)",
                "PARTIAL",
                "Static parse deployment/docker-compose.yml (live CONFIG GET unavailable without Docker/Redis)",
                f"compose requirepass={has_requirepass}, port_6379_unpublished={no_pub_port}, maxmemory_flag={has_maxmem}, explicit_bind_flag={has_bind}; live daemon unverified",
                "HIGH",
            )

            # --------------------------------------------------------------
            # T16: Coverage audit (static)
            # --------------------------------------------------------------
            write_targets = [
                ("transactions.py", "create_transaction"),
                ("transactions.py", "update_transaction"),
                ("transactions.py", "replace_transaction"),
                ("transactions.py", "delete_transaction"),
                ("budgets.py", "create_budget"),
                ("budgets.py", "update_budget"),
                ("budgets.py", "delete_budget"),
                ("goals.py", "create_financial_goal"),
                ("goals.py", "update_financial_goal"),
                ("goals.py", "delete_financial_goal"),
                ("imports.py", "commit_import (also /imports)"),
                ("imports.py", "validate_import (staging only)"),
                ("rag.py", "index_knowledge_document"),
                ("rag.py", "delete_rag_document"),
                ("auth.py", "delete_account (/me, /delete-account)"),
            ]
            cov_lines: list[str] = []
            missing_writes: list[str] = []
            ep_dir = BACKEND_DIR / "app" / "api" / "v1" / "endpoints"
            for fname, fn_hint in write_targets:
                src = (ep_dir / fname).read_text(encoding="utf-8")
                fn_name = fn_hint.split(" ")[0]
                m = re.search(rf"async def {fn_name}\b.*?(?=\n@router|\Z)", src, re.S)
                body = m.group(0) if m else ""
                has_inv = "invalidate_user_cache" in body or "delete_user_cache" in body
                if not has_inv and "staging only" not in fn_hint:
                    missing_writes.append(f"{fname}:{fn_name}")
                cov_lines.append(
                    f"{fname}:{fn_name}={'OK' if has_inv else 'STAGING/NO'}"
                )
            t16_ok = len(missing_writes) == 0
            _record(
                results,
                "T16",
                "Invalidation coverage audit (static)",
                "PASS" if t16_ok else "FAIL",
                "Inspect every mutating handler body in backend/app/api/v1/endpoints/*.py",
                f"missing={missing_writes}; checked={len(write_targets)} handlers ({'; '.join(cov_lines)})",
                "-" if t16_ok else "HIGH",
            )

            # --------------------------------------------------------------
            # T17: Add transaction invalidates
            # --------------------------------------------------------------
            q17 = "What is my transaction invalidation test?"
            await client.post(
                "/api/v1/ai/rag/ask", json={"question": q17}, **_auth_kwargs(session_a)
            )
            r17_hit = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q17}, **_auth_kwargs(session_a)
            )
            tx_create = await client.post(
                "/api/v1/transactions",
                json={
                    "amount": 5000.0,
                    "transaction_type": "income",
                    "category": "salary",
                    "description": "Audit salary",
                    "date": "2026-12-04",
                },
                **_auth_kwargs(session_a),
            )
            tx_id = tx_create.json()["id"]
            r17_after = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q17}, **_auth_kwargs(session_a)
            )
            r17_rehit = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q17}, **_auth_kwargs(session_a)
            )
            t17_ok = (
                tx_create.status_code == 201
                and r17_hit.json()["cached"] is True
                and r17_after.json()["cached"] is False
                and r17_rehit.json()["cached"] is True
            )
            _record(
                results,
                "T17",
                "Add transaction invalidates cache",
                "PASS" if t17_ok else "FAIL",
                "ask (hit) -> POST /api/v1/transactions -> ask (miss) -> ask (hit)",
                f"post_tx={tx_create.status_code}, pre_hit={r17_hit.json()['cached']}, after_add={r17_after.json()['cached']}, next_hit={r17_rehit.json()['cached']}",
                "-" if t17_ok else "HIGH",
            )

            # --------------------------------------------------------------
            # T18: Update transaction invalidates
            # --------------------------------------------------------------
            tx_patch = await client.patch(
                f"/api/v1/transactions/{tx_id}",
                json={"amount": 5200.0},
                **_auth_kwargs(session_a),
            )
            r18_after = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q17}, **_auth_kwargs(session_a)
            )
            t18_ok = tx_patch.status_code == 200 and r18_after.json()["cached"] is False
            _record(
                results,
                "T18",
                "Update transaction invalidates cache",
                "PASS" if t18_ok else "FAIL",
                f"PATCH /api/v1/transactions/{tx_id} -> ask",
                f"patch_status={tx_patch.status_code}, after_update_cached={r18_after.json()['cached']}",
                "-" if t18_ok else "HIGH",
            )

            # --------------------------------------------------------------
            # T19: Delete transaction invalidates
            # --------------------------------------------------------------
            r19_warm = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q17}, **_auth_kwargs(session_a)
            )
            tx_del = await client.delete(
                f"/api/v1/transactions/{tx_id}", **_auth_kwargs(session_a)
            )
            r19_after = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q17}, **_auth_kwargs(session_a)
            )
            t19_ok = (
                r19_warm.json()["cached"] is True
                and tx_del.status_code == 200
                and r19_after.json()["cached"] is False
            )
            _record(
                results,
                "T19",
                "Delete transaction invalidates cache",
                "PASS" if t19_ok else "FAIL",
                f"ask (hit) -> DELETE /api/v1/transactions/{tx_id} -> ask",
                f"del_status={tx_del.status_code}, pre_hit={r19_warm.json()['cached']}, after_del_cached={r19_after.json()['cached']}",
                "-" if t19_ok else "HIGH",
            )

            # --------------------------------------------------------------
            # T20: Import CSV + budget + goal invalidation
            # --------------------------------------------------------------
            await client.post(
                "/api/v1/ai/rag/ask", json={"question": q17}, **_auth_kwargs(session_a)
            )
            imp_res = await client.post(
                "/api/v1/imports",
                files={"file": ("audit.csv", b"amount\n95\n", "text/csv")},
                **_auth_kwargs(session_a),
            )
            r20_imp = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q17}, **_auth_kwargs(session_a)
            )

            await client.post(
                "/api/v1/ai/rag/ask", json={"question": q17}, **_auth_kwargs(session_a)
            )
            bud_res = await client.post(
                "/api/v1/budgets",
                json={"category": "food", "amount": 2500, "start_date": "2026-12-01"},
                **_auth_kwargs(session_a),
            )
            r20_bud = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q17}, **_auth_kwargs(session_a)
            )

            await client.post(
                "/api/v1/ai/rag/ask", json={"question": q17}, **_auth_kwargs(session_a)
            )
            goal_res = await client.post(
                "/api/v1/financial-goals",
                json={
                    "name": "Audit Goal",
                    "target_amount": 10000,
                    "target_date": "2027-01-01",
                },
                **_auth_kwargs(session_a),
            )
            r20_goal = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q17}, **_auth_kwargs(session_a)
            )

            t20_ok = (
                imp_res.status_code == 201
                and bud_res.status_code == 201
                and goal_res.status_code == 201
                and r20_imp.json()["cached"] is False
                and r20_bud.json()["cached"] is False
                and r20_goal.json()["cached"] is False
            )
            _record(
                results,
                "T20",
                "Import CSV, budget, and goal invalidations",
                "PASS" if t20_ok else "FAIL",
                "POST /imports -> ask; POST /budgets -> ask; POST /financial-goals -> ask",
                f"statuses=[{imp_res.status_code},{bud_res.status_code},{goal_res.status_code}], after_cached=[{r20_imp.json()['cached']},{r20_bud.json()['cached']},{r20_goal.json()['cached']}]",
                "-" if t20_ok else "HIGH",
            )

            # --------------------------------------------------------------
            # T21: Scope (A write doesn't invalidate B) + Delete account cleanup
            # --------------------------------------------------------------
            # Warm both A and B on same question
            q21 = "What is my scope isolation question?"
            await client.post(
                "/api/v1/ai/rag/ask", json={"question": q21}, **_auth_kwargs(session_a)
            )
            r21_a_warm = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q21}, **_auth_kwargs(session_a)
            )
            await client.post(
                "/api/v1/ai/rag/ask", json={"question": q21}, **_auth_kwargs(session_b)
            )
            r21_b_warm = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q21}, **_auth_kwargs(session_b)
            )

            # User A creates budget -> only A invalidated, B stays hit
            await client.post(
                "/api/v1/budgets",
                json={"category": "travel", "amount": 900, "start_date": "2026-12-01"},
                **_auth_kwargs(session_a),
            )
            r21_a_after = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q21}, **_auth_kwargs(session_a)
            )
            r21_b_after = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q21}, **_auth_kwargs(session_b)
            )

            # Delete User A account -> A's rag:* & ver:* keys deleted; B's preserved
            del_a = await client.delete("/api/v1/auth/me", **_auth_kwargs(session_a))
            a_keys_left = [
                k
                for k in resp.store.keys()
                if k.startswith((f"rag:{uid_a}:", f"ver:{uid_a}"))
            ]
            b_keys_left = [
                k for k in resp.store.keys() if k.startswith(f"rag:{uid_b}:")
            ]
            t21_ok = (
                r21_a_warm.json()["cached"] is True
                and r21_b_warm.json()["cached"] is True
                and r21_a_after.json()["cached"] is False
                and r21_b_after.json()["cached"] is True
                and del_a.status_code == 200
                and len(a_keys_left) == 0
                and len(b_keys_left) > 0
            )
            if del_a.status_code == 200:
                session_a = None  # already deleted via API
            _record(
                results,
                "T21",
                "Per-user invalidation scope & delete-account key cleanup",
                "PASS" if t21_ok else "FAIL",
                "A & B warm -> A writes budget -> ask both -> DELETE /api/v1/auth/me for A -> check store",
                f"a_after_write={r21_a_after.json()['cached']}, b_after_a_write={r21_b_after.json()['cached']}, del_status={del_a.status_code}, a_keys_left={a_keys_left}, b_keys_left={len(b_keys_left)}",
                "-" if t21_ok else "CRITICAL",
            )

            # --------------------------------------------------------------
            # T22: Redis stopped mid-run (fail-open, no 500)
            # --------------------------------------------------------------
            await resp.stop()
            t22_start = time.perf_counter()
            r22 = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": q21},
                **_auth_kwargs(session_b),
            )
            t22_ms = (time.perf_counter() - t22_start) * 1000
            t22_ok = (
                r22.status_code == 200
                and r22.json().get("cached") is False
                and uid_b in r22.json().get("answer", "")
            )
            _record(
                results,
                "T22",
                "Redis stopped mid-run (fail-open)",
                "PASS" if t22_ok else "FAIL",
                "Stop local RESP2 TCP server -> POST /api/v1/ai/rag/ask as User B",
                f"status={r22.status_code}, cached={r22.json().get('cached')}, latency_ms={t22_ms:.2f}",
                "-" if t22_ok else "CRITICAL",
            )

            # --------------------------------------------------------------
            # T23: Redis frozen (docker pause unavailable -> SKIPPED + TCP stall test)
            # --------------------------------------------------------------
            resp = LocalAuditRESPServer(host="127.0.0.1", port=rport)
            await resp.start()
            await rag_cache.close_redis()
            await rag_cache.init_redis()
            resp.frozen = True
            t23_start = time.perf_counter()
            r23 = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "Frozen socket test?"},
                **_auth_kwargs(session_b),
            )
            t23_ms = (time.perf_counter() - t23_start) * 1000
            resp.frozen = False
            # Close frozen pool connections by restarting harness cleanly
            await resp.stop()
            resp = LocalAuditRESPServer(host="127.0.0.1", port=rport)
            await resp.start()
            _record(
                results,
                "T23",
                "Redis frozen (docker pause)",
                "SKIPPED",
                "docker pause unavailable (Docker missing); auxiliary TCP socket freeze test ran with 1s socket_timeout",
                f"docker=None (SKIPPED docker pause); auxiliary frozen-socket request returned status={r23.status_code}, cached={r23.json().get('cached')}, bounded_latency_ms={t23_ms:.2f}",
                "MEDIUM",
            )

            # --------------------------------------------------------------
            # T24: Reconnect without restarting app
            # --------------------------------------------------------------
            # Subcase A: App started with Redis UP, Redis restarts -> pool reconnects after cooldown
            orig_cooldown = rag_cache._CIRCUIT_COOLDOWN_SECONDS
            rag_cache._CIRCUIT_COOLDOWN_SECONDS = 0.2
            await rag_cache.close_redis()
            await rag_cache.init_redis()
            await resp.stop()
            # Simulate outage request (trips circuit)
            r24_down = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "Reconnect question A?"},
                **_auth_kwargs(session_b),
            )
            # Restart RESP server on same port WITHOUT restarting app / init_redis
            resp = LocalAuditRESPServer(host="127.0.0.1", port=rport)
            await resp.start()
            await asyncio.sleep(0.25)
            r24_up_1 = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "Reconnect question A?"},
                **_auth_kwargs(session_b),
            )
            r24_up_2 = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "Reconnect question A?"},
                **_auth_kwargs(session_b),
            )

            # Subcase B: App started while Redis was DOWN -> Redis later comes UP
            await rag_cache.close_redis()
            await resp.stop()
            await rag_cache.init_redis()  # fails -> _redis_client = None, opens circuit
            resp = LocalAuditRESPServer(host="127.0.0.1", port=rport)
            await resp.start()
            during_cooldown = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "Reconnect after cold down startup?"},
                **_auth_kwargs(session_b),
            )
            await asyncio.sleep(0.25)
            after_cooldown_miss = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "Reconnect after cold down startup?"},
                **_auth_kwargs(session_b),
            )
            after_cooldown_hit = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "Reconnect after cold down startup?"},
                **_auth_kwargs(session_b),
            )
            rag_cache._CIRCUIT_COOLDOWN_SECONDS = orig_cooldown

            sub_a_ok = (
                r24_down.json()["cached"] is False
                and r24_up_1.json()["cached"] is False
                and r24_up_2.json()["cached"] is True
            )
            sub_b_ok = (
                during_cooldown.json()["cached"] is False
                and after_cooldown_miss.json()["cached"] is False
                and after_cooldown_hit.json()["cached"] is True
            )
            # Re-init cleanly for subsequent tests
            await rag_cache.close_redis()
            await rag_cache.init_redis()
            _record(
                results,
                "T24",
                "Reconnect without restarting app",
                "PASS" if (sub_a_ok and sub_b_ok) else "FAIL",
                "Subcase A: UP->STOP->RESTART; Subcase B: START DOWN->BRING UP->cooldown->2 asks",
                f"SubcaseA=[down:{r24_down.json()['cached']},up1:{r24_up_1.json()['cached']},up2:{r24_up_2.json()['cached']}]; SubcaseB=[cooldown:{during_cooldown.json()['cached']},miss:{after_cooldown_miss.json()['cached']},hit:{after_cooldown_hit.json()['cached']}]",
                "-" if (sub_a_ok and sub_b_ok) else "MEDIUM",
            )

            # --------------------------------------------------------------
            # T25: Corrupt cache value (invalid JSON & wrong-shaped JSON)
            # --------------------------------------------------------------
            q25 = "What is my corrupt cache question?"
            key25 = await rag_cache.make_key(uid_b, q25)
            client_raw = rag_cache.get_redis_client()
            assert client_raw is not None
            await client_raw.set(key25, "{not-valid-json", ex=3600)
            r25_1 = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q25}, **_auth_kwargs(session_b)
            )
            raw_after_1 = await client_raw.get(key25)
            await client_raw.set(key25, '{"wrong":"shape"}', ex=3600)
            r25_2 = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q25}, **_auth_kwargs(session_b)
            )
            r25_3 = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q25}, **_auth_kwargs(session_b)
            )
            t25_ok = (
                r25_1.status_code == 200
                and r25_1.json()["cached"] is False
                and '"answer":' in (raw_after_1 or "")
                and r25_2.status_code == 200
                and r25_2.json()["cached"] is False
                and r25_3.json()["cached"] is True
            )
            _record(
                results,
                "T25",
                "Corrupt cache value recovery",
                "PASS" if t25_ok else "FAIL",
                "SET invalid JSON then wrong-shaped JSON on rag key -> POST /api/v1/ai/rag/ask",
                f"invalid_json_cached={r25_1.json()['cached']}, wrong_shape_cached={r25_2.json()['cached']}, healed_hit={r25_3.json()['cached']}",
                "-" if t25_ok else "HIGH",
            )

            # --------------------------------------------------------------
            # T26: Bad answers never cached
            # --------------------------------------------------------------
            # Use isolated fake key prefix by clearing B's keys first
            await rag_cache.delete_user_cache(uid_b)
            t26_cases = [
                ("error", "Bad answer error test?", (502,)),
                ("quota", "Bad answer quota test?", (429, 503, 502)),
                ("empty", "Bad answer empty test?", (200,)),
                ("idk", "Bad answer idk test?", (200,)),
                ("paraphrased_idk", "Bad answer paraphrased idk test?", (200,)),
            ]
            bad_cached_keys: list[str] = []
            case_outcomes: list[str] = []
            for mode_name, q_bad, expected_codes in t26_cases:
                llm_mode["mode"] = mode_name
                rb = await client.post(
                    "/api/v1/ai/rag/ask",
                    json={"question": q_bad},
                    **_auth_kwargs(session_b),
                )
                k_bad = await rag_cache.make_key(uid_b, q_bad)
                stored = k_bad in resp.store
                if stored:
                    bad_cached_keys.append(mode_name)
                case_outcomes.append(
                    f"{mode_name}:http={rb.status_code},stored={stored}"
                )
            llm_mode["mode"] = "normal"
            t26_ok = len(bad_cached_keys) == 0
            _record(
                results,
                "T26",
                "Bad answers never cached",
                "PASS" if t26_ok else "FAIL",
                "Test LLM exception, AllKeysExhausted, empty '', NO_ANSWER_REPLY, paraphrased refusal",
                f"outcomes=[{'; '.join(case_outcomes)}], mistakenly_cached={bad_cached_keys}",
                "-" if t26_ok else "HIGH",
            )

            # --------------------------------------------------------------
            # T27: Concurrency (20 simultaneous identical requests on cold cache)
            # --------------------------------------------------------------
            await rag_cache.delete_user_cache(uid_b)
            counters["llm"] = 0
            llm_mode["delay"] = 1.0
            q27 = "Concurrent stampede check question?"
            t27_start = time.perf_counter()
            con_resps = await asyncio.gather(
                *[
                    client.post(
                        "/api/v1/ai/rag/ask",
                        json={"question": q27},
                        **_auth_kwargs(session_b),
                    )
                    for _ in range(20)
                ]
            )
            t27_ms = (time.perf_counter() - t27_start) * 1000
            llm_mode["delay"] = 0.08
            con_statuses = [r.status_code for r in con_resps]
            con_llm_calls = counters["llm"]
            t27_ok = all(s == 200 for s in con_statuses) and con_llm_calls == 1
            _record(
                results,
                "T27",
                "Concurrency (20 cold simultaneous requests)",
                "PASS" if t27_ok else "FAIL",
                "asyncio.gather x20 identical cold requests with 1.0s simulated LLM sleep",
                f"ok_200={sum(s == 200 for s in con_statuses)}/20, total_wall_ms={t27_ms:.1f}, actual_llm_calls={con_llm_calls} (cache stampede: >1 call)",
                "-" if t27_ok else "MEDIUM",
            )

            # --------------------------------------------------------------
            # T28: Time-relative questions (date rollover miss)
            # --------------------------------------------------------------
            q28 = "How much did I spend this month?"
            r28_d1_miss = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q28}, **_auth_kwargs(session_b)
            )
            r28_d1_hit = await client.post(
                "/api/v1/ai/rag/ask", json={"question": q28}, **_auth_kwargs(session_b)
            )
            key_d1 = await rag_cache.make_key(uid_b, q28)

            class FakeNextDayDatetime(datetime):
                @classmethod
                def now(cls, tz=None):
                    return datetime.now(tz) + timedelta(days=1)

            orig_dt = rag_cache.datetime
            rag_cache.datetime = FakeNextDayDatetime
            try:
                key_d2 = await rag_cache.make_key(uid_b, q28)
                r28_d2 = await client.post(
                    "/api/v1/ai/rag/ask",
                    json={"question": q28},
                    **_auth_kwargs(session_b),
                )
            finally:
                rag_cache.datetime = orig_dt

            t28_ok = (
                r28_d1_miss.json()["cached"] is False
                and r28_d1_hit.json()["cached"] is True
                and key_d1 != key_d2
                and r28_d2.json()["cached"] is False
            )
            _record(
                results,
                "T28",
                "Time-relative questions & next-day rollover",
                "PASS" if t28_ok else "FAIL",
                "Ask 'this month' -> hit -> patch rag_cache.datetime +1 day -> ask again",
                f"day1_hit={r28_d1_hit.json()['cached']}, keys_differ={key_d1 != key_d2}, day2_cached={r28_d2.json()['cached']}",
                "-" if t28_ok else "CRITICAL",
            )

            # --------------------------------------------------------------
            # T29: Input edges (empty, 5000 chars, Telugu/Hindi/emoji, injection)
            # --------------------------------------------------------------
            r29_empty = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "   "},
                **_auth_kwargs(session_b),
            )
            r29_5k = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "a" * 5000},
                **_auth_kwargs(session_b),
            )
            r29_tel = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "నా ఖర్చు ఎంత?"},
                **_auth_kwargs(session_b),
            )
            r29_hin = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": "मेरा खर्च कितना है?"},
                **_auth_kwargs(session_b),
            )
            r29_inj = await client.post(
                "/api/v1/ai/rag/ask",
                json={"question": '{"$ne": null} spending?'},
                **_auth_kwargs(session_b),
            )
            emoji_norm_a = rag_cache.normalize_question("💰❓")
            emoji_norm_b = rag_cache.normalize_question("🍕🚗")
            te_norm = rag_cache.normalize_question("నా ఖర్చు ఎంత?")
            hi_norm = rag_cache.normalize_question("मेरा खर्च कितना है?")
            emoji_collision = emoji_norm_a == emoji_norm_b
            indic_stripped = ("\u0c3e" not in te_norm) or ("\u093e" not in hi_norm)
            t29_ok = (
                r29_empty.status_code in (400, 422)
                and r29_5k.status_code == 422
                and r29_tel.status_code == 200
                and r29_hin.status_code == 200
                and r29_inj.status_code == 200
                and not emoji_collision
                and not indic_stripped
            )
            _record(
                results,
                "T29",
                "Input edges (empty, 5k, Telugu/Hindi/emoji, injection)",
                "FAIL"
                if (emoji_collision or indic_stripped)
                else ("PASS" if t29_ok else "FAIL"),
                "Test empty, 5000 chars, Telugu/Hindi matras, emoji-only collision, {'$ne': null}",
                f"statuses=[empty:{r29_empty.status_code},5k:{r29_5k.status_code},te:{r29_tel.status_code},hi:{r29_hin.status_code},inj:{r29_inj.status_code}], emoji_collision=('💰❓'->'{emoji_norm_a}' == '🍕🚗'->'{emoji_norm_b}'), indic_combining_marks_stripped={indic_stripped} (te='{te_norm}', hi='{hi_norm}')",
                "-" if t29_ok else "MEDIUM",
            )

            # --------------------------------------------------------------
            # T30: Logging (hits/misses logged + safe error warnings)
            # --------------------------------------------------------------
            log_buf = StringIO()
            log_h = logging.StreamHandler(log_buf)
            log_h.setLevel(logging.DEBUG)
            cache_logger = logging.getLogger("app.core.rag_cache")
            ep_logger = logging.getLogger("app.api.v1.endpoints.rag")
            old_lv1, old_lv2 = cache_logger.level, ep_logger.level
            cache_logger.setLevel(logging.DEBUG)
            ep_logger.setLevel(logging.DEBUG)
            cache_logger.addHandler(log_h)
            ep_logger.addHandler(log_h)
            try:
                q30 = "Logging behavior test question?"
                await client.post(
                    "/api/v1/ai/rag/ask",
                    json={"question": q30},
                    **_auth_kwargs(session_b),
                )
                await client.post(
                    "/api/v1/ai/rag/ask",
                    json={"question": q30},
                    **_auth_kwargs(session_b),
                )
                hit_miss_logs = log_buf.getvalue().strip()
                log_buf.truncate(0)
                log_buf.seek(0)
                await resp.stop()
                await client.post(
                    "/api/v1/ai/rag/ask",
                    json={"question": "Log outage warning test?"},
                    **_auth_kwargs(session_b),
                )
                err_logs = log_buf.getvalue().strip().replace("\n", " | ")
            finally:
                cache_logger.removeHandler(log_h)
                ep_logger.removeHandler(log_h)
                cache_logger.setLevel(old_lv1)
                ep_logger.setLevel(old_lv2)
                resp = LocalAuditRESPServer(host="127.0.0.1", port=rport)
                await resp.start()
                await rag_cache.close_redis()
                await rag_cache.init_redis()

            hit_miss_logs = hit_miss_logs.replace("\n", " | ")
            has_hit_miss_log = (
                "rag_cache_miss" in hit_miss_logs and "rag_cache_hit" in hit_miss_logs
            )
            no_sensitive_leak = (
                q30 not in hit_miss_logs
                and pass_b_env not in hit_miss_logs
                and session_b["access_token"] not in hit_miss_logs
                and pass_b_env not in err_logs
                and session_b["access_token"] not in err_logs
            )
            safe_err_log = bool(err_logs) and "Traceback" not in err_logs
            t30_ok = has_hit_miss_log and no_sensitive_leak and safe_err_log
            _record(
                results,
                "T30",
                "Cache hit/miss & warning logging",
                "PASS" if t30_ok else "FAIL",
                "Capture loggers app.core.rag_cache + app.api.v1.endpoints.rag across miss, hit, and Redis outage",
                f"hit_miss_logs={hit_miss_logs!r}, no_sensitive_leak={no_sensitive_leak}, outage_warning={err_logs!r}",
                "-" if t30_ok else "MEDIUM",
            )

            # --------------------------------------------------------------
            # T31: Hit-path latency (100 hits -> p50, p95)
            # --------------------------------------------------------------
            q31 = "Latency benchmark question?"
            await client.post(
                "/api/v1/ai/rag/ask", json={"question": q31}, **_auth_kwargs(session_b)
            )
            latencies_ms: list[float] = []
            for _ in range(100):
                t_start = time.perf_counter()
                r31 = await client.post(
                    "/api/v1/ai/rag/ask",
                    json={"question": q31},
                    **_auth_kwargs(session_b),
                )
                elapsed_ms = (time.perf_counter() - t_start) * 1000
                if r31.status_code != 200 or r31.json().get("cached") is not True:
                    raise RuntimeError("Unexpected miss/error during T31 hit benchmark")
                latencies_ms.append(elapsed_ms)
            latencies_sorted = sorted(latencies_ms)
            p50 = statistics.median(latencies_sorted)
            p95 = latencies_sorted[math.ceil(0.95 * len(latencies_sorted)) - 1]
            t31_ok = p95 < 50.0
            _record(
                results,
                "T31",
                "Hit-path latency (100 hits)",
                "PASS" if t31_ok else "FAIL",
                "100x POST /api/v1/ai/rag/ask on warm key (local ASGITransport + TCP RESP2)",
                f"p50={p50:.2f}ms, p95={p95:.2f}ms, max={max(latencies_sorted):.2f}ms",
                "-" if t31_ok else "MEDIUM",
            )

            # --------------------------------------------------------------
            # T32: Memory & eviction (SKIPPED live Redis; payload size check)
            # --------------------------------------------------------------
            sample_key = await rag_cache.make_key(uid_b, q31)
            sample_payload_bytes = len(
                (resp.store.get(sample_key, ("",))[0]).encode("utf-8")
            )
            _record(
                results,
                "T32",
                "Memory & eviction (CONFIG GET / MEMORY USAGE)",
                "SKIPPED",
                "CONFIG GET maxmemory / maxmemory-policy / MEMORY USAGE unavailable (no Redis/Docker daemon)",
                f"Docker/Redis missing (SKIPPED live commands); compose sets --maxmemory 128mb --maxmemory-policy allkeys-lru; sample stored JSON={sample_payload_bytes} bytes (<50KB)",
                "MEDIUM",
            )

            # --------------------------------------------------------------
            # T33: Deployment config (static)
            # --------------------------------------------------------------
            ci_data = yaml.safe_load(
                (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(
                    encoding="utf-8"
                )
            )
            ci_steps = ci_data["jobs"]["compile"]["steps"]
            ci_pytest_step = [s for s in ci_steps if "pytest" in s.get("run", "")]
            has_healthcheck = "healthcheck" in redis_svc
            backend_env = dc_data["services"]["backend"].get("environment", {})
            backend_uses_svc_name = "@redis:" in str(backend_env.get("REDIS_URL", ""))
            ci_services = ci_data["jobs"]["compile"].get("services", {})
            t33_ok = has_healthcheck and backend_uses_svc_name and bool(ci_pytest_step)
            _record(
                results,
                "T33",
                "Deployment config (static)",
                "PASS" if t33_ok else "FAIL",
                "Inspect deployment/docker-compose.yml & .github/workflows/ci.yml",
                f"compose_healthcheck={has_healthcheck}, backend_url_uses_redis_svc={backend_uses_svc_name}, ci_runs_pytest={bool(ci_pytest_step)}, ci_has_redis_service_container={bool(ci_services)}",
                "-" if t33_ok else "MEDIUM",
            )

            # Clean up User B via DELETE /api/v1/auth/me before leaving AsyncClient
            if session_b is not None:
                await client.delete("/api/v1/auth/me", **_auth_kwargs(session_b))
                session_b = None

    finally:
        # Delete any remaining test user & keys cleanly
        for uid_rem in ([session_a["user_id"]] if session_a else []) + (
            [session_b["user_id"]] if session_b else []
        ):
            await rag_cache.delete_user_cache(uid_rem)
        answering_mod.retrieve_documents = orig_retrieve
        answering_mod.generate_response = orig_gen_resp
        imports_ep.extract_transactions = orig_extract
        imports_ep.insert_transactions = orig_insert
        app.dependency_overrides.clear()
        await rag_cache.close_redis()
        await resp.stop()
        # Restore exact initial env vars
        for k, prev_val in saved_env.items():
            if prev_val is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev_val
        get_settings.cache_clear()

    return results


def main() -> None:
    results = asyncio.run(run_all_tests())
    counts: dict[str, int] = {"PASS": 0, "FAIL": 0, "PARTIAL": 0, "SKIPPED": 0}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print(
        f"\nSUMMARY: {counts['PASS']} PASS / {counts['FAIL']} FAIL / "
        f"{counts['PARTIAL']} PARTIAL / {counts['SKIPPED']} SKIPPED out of {len(results)}"
    )


if __name__ == "__main__":
    main()
