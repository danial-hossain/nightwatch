import asyncio
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from dotenv import load_dotenv

import app.compiler as compiler
from app.compiler import compile_ruleset

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
requires_api_key = pytest.mark.skipif(
    not os.getenv("GEMINI_API_KEY"),
    reason="GEMINI_API_KEY is required for live Gemini compiler tests",
)


def expected(rule_id, priority, decision, reason, when, *, freeze=False, stop=False):
    return {
        "id": rule_id,
        "priority": priority,
        "enabled": True,
        "when": when,
        "decision": decision,
        "reason": reason,
        "freeze": freeze,
        "stop": stop,
    }


@requires_api_key
def test_night_zero_r1_rule_compiles_exactly():
    night = json.loads((ROOT / "docs" / "Night_Watch_Night_0.json").read_text(encoding="utf-8"))
    ruleset = night["deliveries"][0]["event"]["config"]["rules"]
    started = time.perf_counter()
    compiled = asyncio.run(compile_ruleset(ruleset))
    elapsed = time.perf_counter() - started
    print(f"Night 0 R-1 compile_ruleset: {elapsed:.3f}s")
    assert elapsed < 6.5
    assert [rule.__dict__ for rule in compiled] == [
        expected(
            "R-ATO-02",
            10,
            "DECLINE",
            "ACCOUNT_TAKEOVER",
            {
                "all": [
                    {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
                    {"fact": "counterparty.is_new", "op": "eq", "value": True},
                    {
                        "any": [
                            {"fact": "event.amount", "op": "gte", "value": 50000},
                            {"fact": "f.out_count_10m", "op": "gte", "value": 1},
                        ]
                    },
                ]
            },
            freeze=True,
            stop=True,
        )
    ]


@requires_api_key
def test_night_zero_r2_rules_compile_exactly():
    night = json.loads((ROOT / "docs" / "Night_Watch_Night_0.json").read_text(encoding="utf-8"))
    ruleset = night["deliveries"][4]["event"]["rules"]
    started = time.perf_counter()
    compiled = asyncio.run(compile_ruleset(ruleset))
    elapsed = time.perf_counter() - started
    print(f"Night 0 R-2 compile_ruleset: {elapsed:.3f}s")
    assert elapsed < 6.5
    assert [rule.__dict__ for rule in compiled] == [
        expected(
            "R-ATO-02",
            10,
            "DECLINE",
            "ACCOUNT_TAKEOVER",
            {
                "all": [
                    {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
                    {"fact": "counterparty.is_new", "op": "eq", "value": True},
                    {
                        "any": [
                            {"fact": "event.amount", "op": "gte", "value": 50000},
                            {"fact": "f.out_count_10m", "op": "gte", "value": 1},
                        ]
                    },
                ]
            },
            freeze=True,
            stop=True,
        ),
        expected(
            "R-ATO-03",
            20,
            "HOLD",
            "ACCOUNT_TAKEOVER",
            {
                "all": [
                    {"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
                    {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
                ]
            },
        ),
    ]


def _rule_text(text):
    return {
        "rules": [
            {"id": "test", "priority": 1, "enabled": True, "text": text}
        ]
    }


def test_invalid_compilation_is_retried_once(monkeypatch):
    invalid = json.dumps(
        {
            "when": {"fact": "event.amount", "op": "gte", "value": True},
            "decision": "DECLINE",
            "reason": "CARD_TESTING",
            "freeze": False,
            "stop": False,
        }
    )
    valid = json.dumps(
        {
            "when": {"fact": "event.amount", "op": "gte", "value": 50000},
            "decision": "DECLINE",
            "reason": "CARD_TESTING",
            "freeze": True,
            "stop": False,
        }
    )
    outputs = iter([invalid, valid])
    calls = []

    class FakeModels:
        async def generate_content(self, **_kwargs):
            calls.append(True)
            return SimpleNamespace(text=next(outputs))

    class FakeAsyncClient:
        models = FakeModels()

        async def aclose(self):
            return None

    class FakeClient:
        def __init__(self, *, api_key):
            assert api_key == "test-key"
            self.aio = FakeAsyncClient()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(compiler.genai, "Client", FakeClient)
    monkeypatch.setattr(compiler, "_COMPILED_CACHE", {})
    compiled = asyncio.run(compile_ruleset(_rule_text("retry-case")))
    assert len(calls) == 2
    assert compiled[0].when["value"] == 50000


def test_invalid_compilation_fails_after_one_retry(monkeypatch):
    invalid = json.dumps(
        {
            "when": {"fact": "event.amount", "op": "gte", "value": True},
            "decision": "DECLINE",
            "reason": "CARD_TESTING",
            "freeze": False,
            "stop": False,
        }
    )
    calls = []

    class FakeModels:
        async def generate_content(self, **_kwargs):
            calls.append(True)
            return SimpleNamespace(text=invalid)

    class FakeAsyncClient:
        models = FakeModels()

        async def aclose(self):
            return None

    class FakeClient:
        def __init__(self, *, api_key):
            assert api_key == "test-key"
            self.aio = FakeAsyncClient()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(compiler.genai, "Client", FakeClient)
    monkeypatch.setattr(compiler, "_COMPILED_CACHE", {})
    with pytest.raises(compiler.CompileError):
        asyncio.run(compile_ruleset(_rule_text("invalid-twice")))
    assert len(calls) == 2


def test_rules_compile_in_parallel_and_cache_by_text(monkeypatch):
    active = 0
    max_active = 0
    calls = 0
    response_text = json.dumps(
        {
            "when": {"all": []},
            "decision": "APPROVE",
            "reason": "NONE",
            "freeze": False,
            "stop": False,
        }
    )

    class FakeModels:
        async def generate_content(self, **kwargs):
            nonlocal active, max_active, calls
            assert set(kwargs) == {"model", "contents", "config"}
            assert kwargs["config"].model_fields_set == {
                "system_instruction",
                "temperature",
                "response_mime_type",
            }
            calls += 1
            active += 1
            max_active = max(max_active, active)
            await asyncio.sleep(0.01)
            active -= 1
            return SimpleNamespace(text=response_text)

    class FakeAsyncClient:
        models = FakeModels()

        async def aclose(self):
            return None

    class FakeClient:
        def __init__(self, *, api_key):
            assert api_key == "test-key"
            self.aio = FakeAsyncClient()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(compiler.genai, "Client", FakeClient)
    monkeypatch.setattr(compiler, "_COMPILED_CACHE", {})
    first = {
        "rules": [
            {"id": "a", "priority": 1, "enabled": True, "text": "parallel-a"},
            {"id": "b", "priority": 2, "enabled": True, "text": "parallel-b"},
        ]
    }
    compiled = asyncio.run(compile_ruleset(first))
    assert len(compiled) == 2
    assert max_active == 2
    assert calls == 2

    first["rules"][0]["priority"] = 10
    cached = asyncio.run(compile_ruleset(first))
    assert cached[0].priority == 10
    assert calls == 2


def test_timed_out_first_call_is_not_retried(monkeypatch):
    calls = []

    class FakeModels:
        async def generate_content(self, **_kwargs):
            calls.append(True)
            await asyncio.sleep(0.2)

    class FakeAsyncClient:
        models = FakeModels()

        async def aclose(self):
            return None

    class FakeClient:
        def __init__(self, *, api_key):
            self.aio = FakeAsyncClient()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(compiler.genai, "Client", FakeClient)
    monkeypatch.setattr(compiler, "_COMPILED_CACHE", {})
    monkeypatch.setattr(compiler, "_COMPILE_DEADLINE_SECONDS", 0.05)
    with pytest.raises(compiler.CompileError):
        asyncio.run(compile_ruleset(_rule_text("timeout-no-retry")))
    assert len(calls) == 1


def test_invalid_result_is_not_retried_without_two_seconds_left(monkeypatch):
    invalid = json.dumps(
        {
            "when": {"fact": "event.amount", "op": "gte", "value": True},
            "decision": "DECLINE",
            "reason": "CARD_TESTING",
            "freeze": False,
            "stop": False,
        }
    )
    calls = []

    class FakeModels:
        async def generate_content(self, **_kwargs):
            calls.append(True)
            return SimpleNamespace(text=invalid)

    class FakeAsyncClient:
        models = FakeModels()

        async def aclose(self):
            return None

    class FakeClient:
        def __init__(self, *, api_key):
            self.aio = FakeAsyncClient()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(compiler.genai, "Client", FakeClient)
    monkeypatch.setattr(compiler, "_COMPILED_CACHE", {})
    monkeypatch.setattr(compiler, "_COMPILE_DEADLINE_SECONDS", 0.05)
    monkeypatch.setattr(compiler, "_RETRY_MIN_REMAINING_SECONDS", 0.06)
    with pytest.raises(compiler.CompileError, match="insufficient time"):
        asyncio.run(compile_ruleset(_rule_text("invalid-no-time")))
    assert len(calls) == 1


