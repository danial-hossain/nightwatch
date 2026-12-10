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
<<<<<<< HEAD
            }
=======
                "thinking_config",
            }
            assert (
                kwargs["config"].thinking_config.thinking_level.value.lower()
                == "minimal"
            )
>>>>>>> b4fe1e6 (compiler: retry 429/500/503, fallback models, 14s deadline)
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
<<<<<<< HEAD
    monkeypatch.setattr(compiler, "_COMPILE_DEADLINE_SECONDS", 0.05)
    with pytest.raises(compiler.CompileError):
        asyncio.run(compile_ruleset(_rule_text("timeout-no-retry")))
=======
    with pytest.raises(compiler.CompileError):
        asyncio.run(compile_ruleset(_rule_text("timeout-no-retry"), deadline_s=0.05))
>>>>>>> b4fe1e6 (compiler: retry 429/500/503, fallback models, 14s deadline)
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
<<<<<<< HEAD
    monkeypatch.setattr(compiler, "_COMPILE_DEADLINE_SECONDS", 0.05)
    monkeypatch.setattr(compiler, "_RETRY_MIN_REMAINING_SECONDS", 0.06)
    with pytest.raises(compiler.CompileError, match="insufficient time"):
        asyncio.run(compile_ruleset(_rule_text("invalid-no-time")))
    assert len(calls) == 1


=======
    monkeypatch.setattr(compiler, "_RETRY_MIN_REMAINING_SECONDS", 0.06)
    with pytest.raises(compiler.CompileError, match="invalid rule JSON"):
        asyncio.run(compile_ruleset(_rule_text("invalid-no-time"), deadline_s=0.05))
    assert len(calls) == 1


def test_invalid_thinking_config_falls_back_and_is_remembered(monkeypatch):
    response_text = json.dumps(
        {
            "when": {"all": []},
            "decision": "APPROVE",
            "reason": "NONE",
            "freeze": False,
            "stop": False,
        }
    )
    configs = []

    class FakeModels:
        async def generate_content(self, **kwargs):
            config = kwargs["config"]
            configs.append(config)
            if "thinking_config" in config.model_fields_set:
                raise RuntimeError(
                    "400 INVALID_ARGUMENT: Request contains an invalid argument"
                )
            return SimpleNamespace(text=response_text)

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
    monkeypatch.setattr(compiler, "_THINKING_CONFIG_UNSUPPORTED", False)

    first = asyncio.run(compile_ruleset(_rule_text("thinking-rejected-first")))
    second = asyncio.run(compile_ruleset(_rule_text("thinking-rejected-later")))

    assert first[0].decision == second[0].decision == "APPROVE"
    assert len(configs) == 3
    assert "thinking_config" in configs[0].model_fields_set
    assert "thinking_config" not in configs[1].model_fields_set
    assert "thinking_config" not in configs[2].model_fields_set
    assert compiler._THINKING_CONFIG_UNSUPPORTED is True


def test_compile_ruleset_logs_duration(caplog):
    with caplog.at_level("INFO", logger="app.compiler"):
        asyncio.run(compile_ruleset({"rules": []}))
    assert "Ruleset compilation finished in" in caplog.text


@pytest.mark.parametrize("status", [429, 500, 503])
def test_transient_status_codes_are_retryable(status):
    class ApiError(Exception):
        code = status

    assert compiler._is_retryable_request_error(ApiError(str(status)))


def test_retryable_connection_errors():
    assert compiler._is_retryable_request_error(ConnectionError("disconnected"))
    assert compiler._is_retryable_request_error(TimeoutError("timed out"))


def test_503_then_success_retries_the_same_model(monkeypatch):
    response_text = json.dumps(
        {
            "when": {"all": []},
            "decision": "APPROVE",
            "reason": "NONE",
            "freeze": False,
            "stop": False,
        }
    )
    calls = []

    class ApiError(Exception):
        code = 503

    class FakeModels:
        async def generate_content(self, **kwargs):
            calls.append(kwargs["model"])
            if len(calls) == 1:
                raise ApiError("503 UNAVAILABLE")
            return SimpleNamespace(text=response_text)

    class FakeAsyncClient:
        models = FakeModels()

        async def aclose(self):
            return None

    class FakeClient:
        def __init__(self, *, api_key):
            self.aio = FakeAsyncClient()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_FALLBACK_MODELS", "")
    monkeypatch.setattr(compiler.genai, "Client", FakeClient)
    monkeypatch.setattr(compiler, "_COMPILED_CACHE", {})
    monkeypatch.setattr(compiler, "_UNAVAILABLE_MODELS", set())
    monkeypatch.setattr(compiler, "_THINKING_CONFIG_UNSUPPORTED", False)

    compiled = asyncio.run(compile_ruleset(_rule_text("503-then-success")))

    assert compiled[0].decision == "APPROVE"
    assert calls == [compiler.MODEL_NAME, compiler.MODEL_NAME]


def test_404_fallback_model_is_skipped_for_process(monkeypatch):
    response_text = json.dumps(
        {
            "when": {"all": []},
            "decision": "APPROVE",
            "reason": "NONE",
            "freeze": False,
            "stop": False,
        }
    )
    calls = []

    class ApiError(Exception):
        def __init__(self, code, message):
            self.code = code
            super().__init__(message)

    class FakeModels:
        async def generate_content(self, **kwargs):
            model = kwargs["model"]
            calls.append(model)
            if model == "main-model":
                raise ApiError(503, "503 UNAVAILABLE")
            if model == "fallback-missing":
                raise ApiError(404, "404 NOT_FOUND")
            return SimpleNamespace(text=response_text)

    class FakeAsyncClient:
        models = FakeModels()

        async def aclose(self):
            return None

    class FakeClient:
        def __init__(self, *, api_key):
            self.aio = FakeAsyncClient()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv(
        "GEMINI_FALLBACK_MODELS", "fallback-missing,fallback-good"
    )
    monkeypatch.setattr(compiler.genai, "Client", FakeClient)
    monkeypatch.setattr(compiler, "MODEL_NAME", "main-model")
    monkeypatch.setattr(compiler, "_COMPILED_CACHE", {})
    monkeypatch.setattr(compiler, "_UNAVAILABLE_MODELS", set())
    monkeypatch.setattr(compiler, "_THINKING_CONFIG_UNSUPPORTED", False)
    monkeypatch.setattr(compiler, "_RETRY_BACKOFF_INITIAL_SECONDS", 0.001)
    monkeypatch.setattr(compiler, "_RETRY_BACKOFF_MAX_SECONDS", 0.002)

    first = asyncio.run(compile_ruleset(_rule_text("fallback-first")))
    second = asyncio.run(compile_ruleset(_rule_text("fallback-second")))

    assert first[0].decision == second[0].decision == "APPROVE"
    assert calls.count("main-model") == 4
    assert calls.count("fallback-missing") == 1
    assert calls.count("fallback-good") == 2
    assert "fallback-missing" in compiler._UNAVAILABLE_MODELS


>>>>>>> b4fe1e6 (compiler: retry 429/500/503, fallback models, 14s deadline)
