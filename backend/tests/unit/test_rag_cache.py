import asyncio
import fnmatch
import time

import pytest
from app.api.deps import get_current_user
from app.core import rag_cache
from app.core.config import get_settings
from app.main import app


@pytest.fixture(autouse=True)
def _reset_rag_cache_circuit(monkeypatch):
    monkeypatch.setattr(rag_cache, "_circuit_open_until", 0.0)


class _FakeAsyncRedis:
    """Minimal in-memory async Redis stub supporting fail-open injection."""

    def __init__(self, *, fail_on: set[str] | None = None):
        self.store: dict[str, tuple[str, int | None]] = {}
        self.fail_on = fail_on or set()

    def _maybe_fail(self, op: str) -> None:
        if op in self.fail_on:
            raise ConnectionError(f"Simulated Redis outage during {op}")

    async def get(self, key: str) -> str | None:
        self._maybe_fail("get")
        item = self.store.get(key)
        return item[0] if item else None

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self._maybe_fail("set")
        self.store[key] = (value, ex)
        return True

    async def incr(self, key: str) -> int:
        self._maybe_fail("incr")
        current = int(self.store[key][0]) if key in self.store else 0
        nxt = current + 1
        self.store[key] = (str(nxt), None)
        return nxt

    async def expire(self, key: str, seconds: int) -> bool:
        self._maybe_fail("expire")
        if key in self.store:
            self.store[key] = (self.store[key][0], seconds)
            return True
        return False

    async def scan_iter(self, match: str = "*"):
        self._maybe_fail("scan_iter")
        for key in list(self.store.keys()):
            if fnmatch.fnmatchcase(key, match):
                yield key

    async def delete(self, *keys: str) -> int:
        self._maybe_fail("delete")
        deleted = 0
        for key in keys:
            if key in self.store:
                del self.store[key]
                deleted += 1
        return deleted


class _LocalTestRESPServer:
    """Minimal local TCP RESP2 server for testing Redis stop/fail-open via redis.asyncio."""

    def __init__(self):
        self.store: dict[str, tuple[str, float | None]] = {}
        self.server = None
        self.port = 0
        self._writers: list[asyncio.StreamWriter] = []

    async def _read_command(self, reader: asyncio.StreamReader) -> list[str] | None:
        line = await reader.readline()
        if not line:
            return None
        if line.startswith(b"*"):
            count = int(line[1:].strip())
            parts = []
            for _ in range(count):
                hdr = await reader.readline()
                if not hdr.startswith(b"$"):
                    return None
                length = int(hdr[1:].strip())
                data = await reader.readexactly(length)
                await reader.readexactly(2)
                parts.append(data.decode("utf-8"))
            return parts
        return line.decode("utf-8").strip().split()

    @staticmethod
    def _encode_bulk(value: str | None) -> bytes:
        if value is None:
            return b"$-1\r\n"
        raw = value.encode("utf-8")
        return f"${len(raw)}\r\n".encode("ascii") + raw + b"\r\n"

    async def _handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self._writers.append(writer)
        try:
            while True:
                args = await self._read_command(reader)
                if not args:
                    break
                cmd = args[0].upper()
                if cmd == "PING":
                    writer.write(
                        b"+PONG\r\n" if len(args) == 1 else self._encode_bulk(args[1])
                    )
                elif cmd in ("CLIENT", "SELECT"):
                    writer.write(b"+OK\r\n")
                elif cmd == "HELLO":
                    writer.write(b"-ERR unknown command\r\n")
                elif cmd == "QUIT":
                    writer.write(b"+OK\r\n")
                    await writer.drain()
                    break
                elif cmd == "GET":
                    item = self.store.get(args[1])
                    writer.write(self._encode_bulk(item[0] if item else None))
                elif cmd == "SET":
                    exp = time.time() + int(args[4]) if len(args) >= 5 else None
                    self.store[args[1]] = (args[2], exp)
                    writer.write(b"+OK\r\n")
                elif cmd in ("INCR", "INCRBY"):
                    delta = int(args[2]) if cmd == "INCRBY" and len(args) > 2 else 1
                    cur = int(self.store[args[1]][0]) if args[1] in self.store else 0
                    nxt = cur + delta
                    self.store[args[1]] = (str(nxt), None)
                    writer.write(f":{nxt}\r\n".encode("ascii"))
                elif cmd == "EXPIRE":
                    key = args[1]
                    if key in self.store:
                        self.store[key] = (
                            self.store[key][0],
                            time.time() + int(args[2]),
                        )
                        writer.write(b":1\r\n")
                    else:
                        writer.write(b":0\r\n")
                elif cmd == "DEL":
                    deleted = sum(1 for k in args[1:] if self.store.pop(k, None))
                    writer.write(f":{deleted}\r\n".encode("ascii"))
                elif cmd == "SCAN":
                    pattern = args[args.index("MATCH") + 1] if "MATCH" in args else "*"
                    keys = [
                        self._encode_bulk(k)
                        for k in self.store
                        if fnmatch.fnmatchcase(k, pattern)
                    ]
                    arr = f"*{len(keys)}\r\n".encode("ascii") + b"".join(keys)
                    writer.write(b"*2\r\n" + self._encode_bulk("0") + arr)
                else:
                    writer.write(f"-ERR unsupported '{cmd}'\r\n".encode("utf-8"))
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionResetError, OSError):
            pass
        finally:
            writer.close()

    async def start(self) -> int:
        self.server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self.port

    async def stop(self) -> None:
        for w in self._writers:
            w.close()
        if self.server is not None:
            self.server.close()
            await self.server.wait_closed()


def test_normalize_question_canonicalizes_whitespace_and_punctuation():
    assert rag_cache.normalize_question("What's my spending?") == "whats my spending"
    assert rag_cache.normalize_question("whats  my SPENDING") == "whats my spending"
    assert (
        rag_cache.normalize_question("  How   much did I spend?! ")
        == "how much did i spend"
    )


async def test_make_key_isolates_users_and_versions(monkeypatch):
    fake_redis = _FakeAsyncRedis()
    monkeypatch.setattr(rag_cache, "_redis_client", fake_redis)

    key_a = await rag_cache.make_key("alice", "What's my spending?")
    key_b = await rag_cache.make_key("bob", "What's my spending?")

    assert key_a.startswith("rag:alice:v0:")
    assert key_b.startswith("rag:bob:v0:")
    assert key_a != key_b

    await rag_cache.invalidate_user_cache("alice")
    key_a_after = await rag_cache.make_key("alice", "What's my spending?")
    key_b_after = await rag_cache.make_key("bob", "What's my spending?")

    assert key_a_after.startswith("rag:alice:v1:")
    assert key_b_after == key_b


async def test_get_and_set_cached_answer_fail_open_on_redis_errors(monkeypatch):
    failing_redis = _FakeAsyncRedis(
        fail_on={"get", "set", "incr", "scan_iter", "delete"}
    )
    monkeypatch.setattr(rag_cache, "_redis_client", failing_redis)

    assert await rag_cache.get_cached_answer("alice", "How much?") is None
    await rag_cache.set_cached_answer("alice", "How much?", answer="₹500", sources=[])
    await rag_cache.invalidate_user_cache("alice")
    await rag_cache.delete_user_cache("alice")


def test_rag_endpoint_user_isolation_and_selective_invalidation(
    client, overrides, monkeypatch
):
    fake_redis = _FakeAsyncRedis()
    monkeypatch.setattr(rag_cache, "_redis_client", fake_redis)

    active_user = {"id": "user_alice", "username": "alice", "is_active": True}
    app.dependency_overrides[get_current_user] = lambda: active_user

    calls_by_user: list[str] = []

    async def stub_rag(*, question, k, user_id, **kwargs):
        calls_by_user.append(user_id)
        return {
            "question": question,
            "answer": f"Private total for {user_id}: ₹9,999.00",
            "sources": [f"{user_id}_ledger.csv"],
            "source_chunks": [],
        }

    monkeypatch.setattr("app.api.v1.endpoints.rag.answer_with_rag", stub_rag)

    # 1. Alice asks -> miss, caches for Alice only
    res_a1 = client.post("/api/v1/ai/rag/ask", json={"question": "What's my balance?"})
    assert res_a1.status_code == 200
    assert res_a1.json()["cached"] is False
    assert "user_alice" in res_a1.json()["answer"]

    # 2. Alice asks again -> cache hit
    res_a2 = client.post("/api/v1/ai/rag/ask", json={"question": "whats  my BALANCE"})
    assert res_a2.status_code == 200
    assert res_a2.json()["cached"] is True

    # 3. Bob asks the EXACT SAME question -> MUST NOT get Alice's cached answer
    active_user.update({"id": "user_bob", "username": "bob"})
    res_b1 = client.post("/api/v1/ai/rag/ask", json={"question": "What's my balance?"})
    assert res_b1.status_code == 200
    assert res_b1.json()["cached"] is False
    assert "user_bob" in res_b1.json()["answer"]
    assert "user_alice" not in res_b1.json()["answer"]

    # 4. Bob repeats -> Bob gets Bob's cached hit
    res_b2 = client.post("/api/v1/ai/rag/ask", json={"question": "What's my balance?"})
    assert res_b2.status_code == 200
    assert res_b2.json()["cached"] is True
    assert "user_bob" in res_b2.json()["answer"]

    # 5. Alice creates a transaction -> invalidates Alice ONLY, Bob remains cached
    active_user.update({"id": "user_alice", "username": "alice"})
    tx = client.post(
        "/api/v1/transactions",
        json={
            "amount": 1500,
            "transaction_type": "income",
            "category": "salary",
            "description": "Freelance",
            "date": "2026-12-04",
        },
    )
    assert tx.status_code == 201

    res_a3 = client.post("/api/v1/ai/rag/ask", json={"question": "What's my balance?"})
    assert res_a3.json()["cached"] is False

    active_user.update({"id": "user_bob", "username": "bob"})
    res_b3 = client.post("/api/v1/ai/rag/ask", json={"question": "What's my balance?"})
    assert res_b3.json()["cached"] is True
    assert calls_by_user == ["user_alice", "user_bob", "user_alice"]


def test_rag_endpoint_never_caches_fallback_answers(client, monkeypatch):
    fake_redis = _FakeAsyncRedis()
    monkeypatch.setattr(rag_cache, "_redis_client", fake_redis)

    async def fallback_rag(*, question, k, user_id, **kwargs):
        return {
            "question": question,
            "answer": "I don't know based on your current financial records.",
            "sources": [],
            "source_chunks": [],
        }

    monkeypatch.setattr("app.api.v1.endpoints.rag.answer_with_rag", fallback_rag)

    first = client.post("/api/v1/ai/rag/ask", json={"question": "How is Mars GDP?"})
    second = client.post("/api/v1/ai/rag/ask", json={"question": "How is Mars GDP?"})

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["cached"] is False
    assert second.json()["cached"] is False
    assert fake_redis.store == {}


async def test_rag_endpoint_continues_normally_when_redis_stops(monkeypatch):
    import httpx

    server = _LocalTestRESPServer()
    port = await server.start()
    monkeypatch.setenv("REDIS_ENABLED", "true")
    monkeypatch.setenv("REDIS_URL", f"redis://127.0.0.1:{port}/0")
    monkeypatch.setenv("CACHE_TTL_SECONDS", "3600")
    get_settings.cache_clear()

    rag_invocations = 0

    async def live_rag(*, question, k, user_id, **kwargs):
        nonlocal rag_invocations
        rag_invocations += 1
        return {
            "question": question,
            "answer": f"Live answer #{rag_invocations}",
            "sources": ["ledger"],
            "source_chunks": [],
        }

    monkeypatch.setattr("app.api.v1.endpoints.rag.answer_with_rag", live_rag)
    app.dependency_overrides[get_current_user] = lambda: {
        "id": "resilient_user",
        "username": "resilient",
        "is_active": True,
    }

    try:
        await rag_cache.init_redis()
        assert rag_cache.get_redis_client() is not None

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8000",
        ) as http_client:
            r1 = await http_client.post(
                "/api/v1/ai/rag/ask", json={"question": "Top expense?"}
            )
            r2 = await http_client.post(
                "/api/v1/ai/rag/ask", json={"question": "top expense"}
            )
            assert r1.status_code == 200 and r1.json()["cached"] is False
            assert r2.status_code == 200 and r2.json()["cached"] is True

            # Simulate Redis container stopping while app stays running
            await server.stop()

            r3 = await http_client.post(
                "/api/v1/ai/rag/ask", json={"question": "Top expense?"}
            )
            assert r3.status_code == 200
            assert r3.json()["cached"] is False
            assert r3.json()["answer"] == "Live answer #2"
    finally:
        await rag_cache.close_redis()
        app.dependency_overrides.clear()
        get_settings.cache_clear()


def test_normalize_question_preserves_decimals_currencies_indic_and_emojis():
    assert rag_cache.normalize_question(
        "Did I spend 100.50 on coffee?"
    ) != rag_cache.normalize_question("Did I spend 10050 on coffee?")
    assert rag_cache.normalize_question(
        "Did I spend $100?"
    ) != rag_cache.normalize_question("Did I spend ₹100?")
    assert "\u0c3e" in rag_cache.normalize_question("నా ఖర్చు ఎంత?")
    assert "\u093e" in rag_cache.normalize_question("मेरा खर्च कितना है?")
    assert rag_cache.normalize_question("💰❓") != rag_cache.normalize_question("🍕🚗")


def test_rag_endpoint_never_caches_paraphrased_refusals(client, monkeypatch):
    fake_redis = _FakeAsyncRedis()
    monkeypatch.setattr(rag_cache, "_redis_client", fake_redis)
    monkeypatch.setattr(rag_cache, "_circuit_open_until", 0.0)

    async def refusal_rag(*, question, k, user_id, **kwargs):
        return {
            "question": question,
            "answer": "Sorry, I couldn't find any matching transactions in your records.",
            "sources": [],
            "source_chunks": [],
        }

    monkeypatch.setattr("app.api.v1.endpoints.rag.answer_with_rag", refusal_rag)

    res1 = client.post("/api/v1/ai/rag/ask", json={"question": "Any crypto trades?"})
    res2 = client.post("/api/v1/ai/rag/ask", json={"question": "Any crypto trades?"})
    assert res1.status_code == 200 and res1.json()["cached"] is False
    assert res2.status_code == 200 and res2.json()["cached"] is False
    assert fake_redis.store == {}


async def test_rag_endpoint_singleflight_prevents_cache_stampede(
    overrides, monkeypatch
):
    import httpx

    fake_redis = _FakeAsyncRedis()
    monkeypatch.setattr(rag_cache, "_redis_client", fake_redis)
    monkeypatch.setattr(rag_cache, "_circuit_open_until", 0.0)

    llm_calls = 0

    async def slow_rag(*, question, k, user_id, **kwargs):
        nonlocal llm_calls
        llm_calls += 1
        await asyncio.sleep(0.1)
        return {
            "question": question,
            "answer": "Computed once: ₹4,200.00",
            "sources": ["ledger.csv"],
            "source_chunks": [],
        }

    monkeypatch.setattr("app.api.v1.endpoints.rag.answer_with_rag", slow_rag)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://127.0.0.1:8000",
    ) as http_client:
        responses = await asyncio.gather(
            *[
                http_client.post(
                    "/api/v1/ai/rag/ask",
                    json={"question": "Concurrent cold question?"},
                )
                for _ in range(10)
            ]
        )

    assert all(r.status_code == 200 for r in responses)
    assert llm_calls == 1
    assert sum(1 for r in responses if r.json()["cached"] is True) == 9


async def test_rag_cache_circuit_breaker_and_lazy_reconnect(monkeypatch):
    server = _LocalTestRESPServer()
    port = await server.start()
    monkeypatch.setenv("REDIS_ENABLED", "true")
    monkeypatch.setenv("REDIS_URL", f"redis://127.0.0.1:{port}/0")
    monkeypatch.setenv("CACHE_TTL_SECONDS", "3600")
    monkeypatch.setattr(rag_cache, "_CIRCUIT_COOLDOWN_SECONDS", 0.1)
    get_settings.cache_clear()

    try:
        # Stop server before init_redis so client starts disconnected
        await server.stop()
        await rag_cache.init_redis()
        assert rag_cache.get_redis_client() is None

        # Bring server up while circuit cooldown elapses
        server = _LocalTestRESPServer()
        server.port = port
        server.server = await asyncio.start_server(server._handle, "127.0.0.1", port)
        await asyncio.sleep(0.15)

        await rag_cache.set_cached_answer(
            "reconnect_u", "What is my balance?", answer="₹100", sources=[]
        )
        hit = await rag_cache.get_cached_answer("reconnect_u", "What is my balance?")
        assert hit is not None and hit["answer"] == "₹100"
    finally:
        await rag_cache.close_redis()
        await server.stop()
        get_settings.cache_clear()


def test_rag_endpoint_insights_mode_caches_and_handles_greetings(
    client, overrides, monkeypatch
):
    from app.api.deps import get_insight_service
    from app.schemas.insights import FinancialRecommendation, SpendingInsightResponse

    fake_redis = _FakeAsyncRedis()
    monkeypatch.setattr(rag_cache, "_redis_client", fake_redis)

    calls = 0

    class StubInsightService:
        @staticmethod
        def quick_reply(question: str):
            from app.services.insights import InsightService

            return InsightService.quick_reply(question)

        async def spending_insights(self, request, *, user_id, rag_fn=None):
            nonlocal calls
            calls += 1
            return SpendingInsightResponse(
                summary=f"Insight for {user_id}: spent ₹500.00 on Food.",
                key_findings=["Food is your top category."],
                recommendations=[
                    FinancialRecommendation(
                        title="Trim dining",
                        explanation="Cook at home twice a week.",
                        estimated_monthly_savings=200.0,
                    )
                ],
                limitations=["Period: current month."],
            )

    app.dependency_overrides[get_insight_service] = lambda: StubInsightService()
    try:
        greeting = client.post(
            "/api/v1/ai/rag/ask",
            json={"question": "hello!", "mode": "insights", "history": []},
        )
        assert greeting.status_code == 200
        assert greeting.json()["cached"] is False
        assert len(greeting.json()["suggestions"]) >= 2
        assert calls == 0

        r1 = client.post(
            "/api/v1/ai/rag/ask",
            json={
                "question": "Where am I spending most?",
                "mode": "insights",
                "include_recommendations": True,
                "history": [],
            },
        )
        r2 = client.post(
            "/api/v1/ai/rag/ask",
            json={
                "question": "where am i spending most",
                "mode": "insights",
                "include_recommendations": True,
                "history": [],
            },
        )
        assert r1.status_code == 200 and r1.json()["cached"] is False
        assert r2.status_code == 200 and r2.json()["cached"] is True
        assert calls == 1
        assert r2.json()["key_findings"] == ["Food is your top category."]
        assert r2.json()["recommendations"][0]["title"] == "Trim dining"
        assert r2.json()["limitations"] == ["Period: current month."]
    finally:
        app.dependency_overrides.pop(get_insight_service, None)


def test_semantic_cache_guardrails_numbers_currencies_time_polarity_and_delete(
    monkeypatch,
):
    fake_redis = _FakeAsyncRedis()
    monkeypatch.setattr(rag_cache, "_redis_client", fake_redis)

    async def _run():
        base_vec = [1.0, 0.0, 0.0, 0.0]
        # cos([1,0,0,0], [0.9711, 0.2387, 0, 0]) == 0.9711 (>= 0.95)
        close_vec = [0.9711, 0.2387, 0.0, 0.0]
        # cos([1,0,0,0], [0.9264, 0.3765, 0, 0]) == 0.9264 (< 0.95)
        far_vec = [0.9264, 0.3765, 0.0, 0.0]

        await rag_cache.set_cached_answer(
            "u-sem",
            "Did I spend ₹100 in January on coffee?",
            answer="You spent ₹100 on coffee in January.",
            sources=["ledger"],
            query_vector=base_vec,
        )

        # Matching invariants + >= 0.95 similarity hits
        hit = await rag_cache.get_semantic_cached_answer(
            "u-sem",
            "Did I spend 100 inr in Jan on coffee?",
            close_vec,
        )
        assert hit is not None
        payload, score = hit
        assert payload["answer"] == "You spent ₹100 on coffee in January."
        assert score >= 0.95

        # Different user never shares semantic cache
        assert (
            await rag_cache.get_semantic_cached_answer(
                "u-other",
                "Did I spend 100 inr in Jan on coffee?",
                close_vec,
            )
            is None
        )

        # Number mismatch rejected even if cosine == 0.9711
        assert (
            await rag_cache.get_semantic_cached_answer(
                "u-sem",
                "Did I spend ₹200 in January on coffee?",
                close_vec,
            )
            is None
        )

        # Currency mismatch rejected
        assert (
            await rag_cache.get_semantic_cached_answer(
                "u-sem",
                "Did I spend $100 in January on coffee?",
                close_vec,
            )
            is None
        )

        # Month mismatch rejected
        assert (
            await rag_cache.get_semantic_cached_answer(
                "u-sem",
                "Did I spend ₹100 in February on coffee?",
                close_vec,
            )
            is None
        )

        # Low cosine (< 0.95) rejected even if signature happens to match
        assert (
            await rag_cache.get_semantic_cached_answer(
                "u-sem",
                "Did I spend ₹100 in January on coffee?",
                far_vec,
            )
            is None
        )

        # Polarity mismatch (first vs last) rejected
        await rag_cache.set_cached_answer(
            "u-sem",
            "What is my last transaction?",
            answer="Your last transaction was ₹450 at Swiggy.",
            sources=["ledger"],
            query_vector=base_vec,
        )
        assert (
            await rag_cache.get_semantic_cached_answer(
                "u-sem",
                "What is my first transaction?",
                close_vec,
            )
            is None
        )

        # Data version bump invalidates previous semantic entries
        await rag_cache.invalidate_user_cache("u-sem")
        assert (
            await rag_cache.get_semantic_cached_answer(
                "u-sem",
                "What is last Transaction I have done?",
                close_vec,
            )
            is None
        )

        # delete_user_cache cleans both rag:{user}:* and rag_sem:{user}:*
        assert any(k.startswith("rag_sem:u-sem:") for k in fake_redis.store)
        await rag_cache.delete_user_cache("u-sem")
        assert not any(k.startswith("rag:u-sem:") for k in fake_redis.store)
        assert not any(k.startswith("rag_sem:u-sem:") for k in fake_redis.store)

    asyncio.run(_run())


def test_rag_endpoint_semantic_cache_hits_rephrased_without_duplicate_answer(
    client, overrides, monkeypatch
):
    from app.api.v1.endpoints import rag as rag_ep

    fake_redis = _FakeAsyncRedis()
    monkeypatch.setattr(rag_cache, "_redis_client", fake_redis)

    vectors = {
        "What is last Transaction ?": [1.0, 0.0, 0.0, 0.0],
        # cosine == 0.9711 >= 0.95, matching polarity="last", time="last"
        "What is last Transaction I have done ?": [0.9711, 0.2387, 0.0, 0.0],
    }

    class StubEmbedder:
        def __init__(self):
            self.embed_calls = 0

        async def aembed_semantic(self, text: str):
            self.embed_calls += 1
            return vectors[text]

    stub_embedder = StubEmbedder()
    monkeypatch.setattr(rag_ep, "get_embedding_model", lambda: stub_embedder)

    rag_calls = 0

    async def fake_answer_with_rag(**kwargs):
        nonlocal rag_calls
        rag_calls += 1
        return {
            "question": kwargs["question"],
            "answer": "Your last transaction was ₹450.00 for Coffee.",
            "sources": ["Ledger 2026"],
            "source_chunks": [],
        }

    monkeypatch.setattr(rag_ep, "answer_with_rag", fake_answer_with_rag)

    r1 = client.post(
        "/api/v1/ai/rag/ask",
        json={"question": "What is last Transaction ?", "history": []},
    )
    r2 = client.post(
        "/api/v1/ai/rag/ask",
        json={"question": "What is last Transaction I have done ?", "history": []},
    )
    r3 = client.post(
        "/api/v1/ai/rag/ask",
        json={"question": "What is last Transaction I have done ?", "history": []},
    )

    assert r1.status_code == 200 and r1.json()["cached"] is False
    assert r2.status_code == 200 and r2.json()["cached"] is True
    assert r3.status_code == 200 and r3.json()["cached"] is True
    assert r2.json()["answer"] == r1.json()["answer"]
    assert rag_calls == 1
    assert stub_embedder.embed_calls == 3
    # Only one rag: answer key should be stored in Redis (no duplicate copy)
    rag_answer_keys = [k for k in fake_redis.store if k.startswith("rag:")]
    assert len(rag_answer_keys) == 1
