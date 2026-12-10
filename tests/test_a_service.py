import asyncio
import copy

import httpx
import pytest

import app.main as main
from app import ledger
from app.contracts import EngineResult
from app.session import SessionManager


def _run(coro):
    return asyncio.run(coro)


def _customer(customer_id="C-1"):
    return {
        "id": customer_id,
        "segment": "SALARIED",
        "age_band": "26-35",
        "account_age_days": 1000,
        "last_active_days": 1,
        "avg_monthly_out": 30000,
        "home_geo": "Rajshahi",
    }


def _ruleset(version="R-1"):
    rules = [
        {
            "id": "R-ATO-02",
            "priority": 10,
            "enabled": True,
            "text": "Night 0 rule",
        }
    ]
    if version == "R-2":
        rules.append(
            {
                "id": "R-ATO-03",
                "priority": 20,
                "enabled": True,
                "text": "Night 0 second rule",
            }
        )
    return {
        "version": version,
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": rules,
    }


def _start(session_id="test-session", balance=10000, capacity=5, gap_timeout_ms=100):
    return {
        "session_id": session_id,
        "seq": 1,
        "type": "SESSION_START",
        "ts": "2026-12-10T22:30:00+06:00",
        "received_at": "2026-12-10T22:30:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:30:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": capacity,
            "gap_timeout_ms": gap_timeout_ms,
            "accounts": [
                {"account_id": "A-1", "customer_id": "C-1", "balance": balance},
                {"account_id": "A-2", "customer_id": "C-2", "balance": 0},
            ],
            "rules": _ruleset(),
        },
    }


def _event(session_id, seq, event_type, **fields):
    event = {
        "session_id": session_id,
        "seq": seq,
        "type": event_type,
        "ts": f"2026-12-10T22:{30 + seq:02}:00+06:00",
        "received_at": f"2026-12-10T22:{30 + seq:02}:01+06:00",
    }
    event.update(fields)
    return event


def _login(session_id, seq):
    return _event(
        session_id,
        seq,
        "LOGIN",
        customer=_customer(),
        device_id="D-1",
        geo="Rajshahi",
        success=True,
    )


def _transfer(session_id, seq, amount=1000, account_id="A-1", rail="NPSB"):
    customer_id = "C-2" if account_id == "A-2" else "C-1"
    counterparty_id = "A-2" if rail == "INTERNAL" else "X-1"
    return _event(
        session_id,
        seq,
        "TRANSFER",
        customer=_customer(customer_id),
        account_id=account_id,
        amount=amount,
        rail=rail,
        device_id="D-1",
        geo="Dhaka",
        counterparty={
            "account_id": counterparty_id,
            "bank": "Example Bank",
            "name": "Payee",
            "first_seen": None,
        },
    )


def _client():
    main.session_manager = SessionManager()
    transport = httpx.ASGITransport(app=main.app)
    return httpx.AsyncClient(transport=transport, base_url="http://test")


async def _post(client, event):
    return await client.post("/decide", json=event)


def test_validation_error_responses_and_invalid_event_does_not_take_turn():
    async def scenario():
        async with _client() as client:
            health = await client.get("/health")
            assert (health.status_code, health.json()) == (200, {"status": "ok"})
            response = await client.post("/decide", content=b"{")
            assert (response.status_code, response.json()) == (
                400,
                {"error": "MALFORMED_JSON"},
            )
            response = await client.post("/decide", json=[])
            assert (response.status_code, response.json()) == (
                400,
                {"error": "MALFORMED_JSON"},
            )
            missing = _start("missing")
            del missing["config"]["accounts"][0]["balance"]
            response = await _post(client, missing)
            assert (response.status_code, response.json()) == (
                400,
                {"error": "MISSING_FIELD"},
            )
            invalid = _start("invalid")
            invalid["config"]["accounts"][0]["balance"] = True
            response = await _post(client, invalid)
            assert (response.status_code, response.json()) == (
                400,
                {"error": "INVALID_FIELD"},
            )
            unknown_type = _event("unknown-type", 1, "NOT_AN_EVENT")
            response = await _post(client, unknown_type)
            assert (response.status_code, response.json()) == (
                400,
                {"error": "UNKNOWN_TYPE"},
            )
            response = await _post(client, _login("not-started", 2))
            assert (response.status_code, response.json()) == (
                400,
                {"error": "UNKNOWN_SESSION"},
            )

            assert (await _post(client, _start("turn"))).status_code == 200
            bad = _transfer("turn", 2, amount=True)
            response = await _post(client, bad)
            assert (response.status_code, response.json()) == (
                400,
                {"error": "INVALID_FIELD"},
            )
            good = _login("turn", 2)
            response = await _post(client, good)
            assert response.status_code == 200

            response = await _post(client, _transfer("turn", 3, account_id="A-nope"))
            assert (response.status_code, response.json()) == (
                400,
                {"error": "UNKNOWN_ACCOUNT"},
            )

    _run(scenario())


def test_duplicate_is_idempotent_and_payload_mismatch_is_rejected():
    async def scenario():
        async with _client() as client:
            await _post(client, _start("duplicate"))
            event = _login("duplicate", 2)
            original = await _post(client, event)
            duplicate = copy.deepcopy(event)
            duplicate["received_at"] = "2026-12-10T23:59:59+06:00"
            replay = await _post(client, duplicate)
            assert (replay.status_code, replay.json()) == (
                original.status_code,
                original.json(),
            )
            mismatch = copy.deepcopy(event)
            mismatch["geo"] = "Dhaka"
            response = await _post(client, mismatch)
            assert (response.status_code, response.json()) == (
                409,
                {"error": "PAYLOAD_MISMATCH"},
            )

    _run(scenario())


def test_out_of_order_event_waits_for_its_turn():
    async def scenario():
        async with _client() as client:
            await _post(client, _start("ordered", gap_timeout_ms=500))
            later = asyncio.create_task(
                _post(client, _event("ordered", 3, "SESSION_END"))
            )
            await asyncio.sleep(0.02)
            earlier = await _post(client, _login("ordered", 2))
            later_response = await later
            assert earlier.status_code == later_response.status_code == 200
            assert earlier.json()["decision"] == "ACK"
            assert later_response.json()["decision"] == "ACK"

    _run(scenario())


def test_gap_timeout_advances_and_late_event_is_stale():
    async def scenario():
        async with _client() as client:
            await _post(client, _start("gap", gap_timeout_ms=40))
            skipped = asyncio.create_task(
                _post(client, _event("gap", 3, "SESSION_END"))
            )
            assert (await skipped).status_code == 200
            stale = await _post(client, _login("gap", 2))
            assert (stale.status_code, stale.json()) == (
                409,
                {"error": "STALE_SEQ"},
            )

    _run(scenario())


def test_insufficient_funds_declines_without_running_rules():
    async def scenario():
        async with _client() as client:
            await _post(client, _start("funds", balance=500))
            response = await _post(client, _transfer("funds", 2, amount=501))
            assert response.status_code == 200
            assert response.json()["decision"] == "DECLINE"
            assert response.json()["reason_codes"] == ["INSUFFICIENT_FUNDS"]
            assert response.json()["balance_after"] == 500
            assert response.json()["facts"] == {}
            assert response.json()["matched_rules"] == []

    _run(scenario())


def test_hold_capacity_exceeded_converts_later_hold_to_approve(monkeypatch):
    def hold(*args, **kwargs):
        return EngineResult("HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], False, {})

    monkeypatch.setattr(ledger.engine, "run_rules", hold)

    async def scenario():
        async with _client() as client:
            await _post(client, _start("capacity", balance=10000, capacity=1))
            first = await _post(client, _transfer("capacity", 2, amount=1000))
            second = await _post(client, _transfer("capacity", 3, amount=1000))
            assert first.json()["decision"] == "HOLD"
            assert second.json()["decision"] == "APPROVE"
            assert second.json()["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
            assert second.json()["matched_rules"] == ["R-ATO-03"]
            assert second.json()["balance_after"] == 8000

    _run(scenario())


def test_freeze_then_decline_later_money_out(monkeypatch):
    def decline(*args, **kwargs):
        return EngineResult("DECLINE", ["ACCOUNT_TAKEOVER"], ["R-ATO-02"], True, {})

    monkeypatch.setattr(ledger.engine, "run_rules", decline)

    async def scenario():
        async with _client() as client:
            await _post(client, _start("freeze", balance=5000))
            first = await _post(client, _transfer("freeze", 2))
            second = await _post(client, _transfer("freeze", 3))
            assert first.json()["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
            assert second.json()["decision"] == "DECLINE"
            assert second.json()["reason_codes"] == ["ACCOUNT_FROZEN"]
            assert second.json()["actions"] == []
            assert second.json()["balance_after"] == 5000

    _run(scenario())


def test_analyst_fraud_releases_hold_and_marks_payee(monkeypatch):
    def hold_then_approve(rules, default, event, ctx):
        if event["seq"] == 2:
            return EngineResult("HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], False, {})
        if event["type"] == "TRANSFER":
            assert "X-1" in ctx.fraud_payees
        return EngineResult("APPROVE", ["NONE"], [], False, {})

    monkeypatch.setattr(ledger.engine, "run_rules", hold_then_approve)

    async def scenario():
        async with _client() as client:
            await _post(client, _start("fraud", balance=5000))
            held = await _post(client, _transfer("fraud", 2, amount=1000))
            verdict = await _post(
                client,
                _event("fraud", 3, "ANALYST_VERDICT", ref_seq=2, verdict="FRAUD"),
            )
            next_transfer = await _post(client, _transfer("fraud", 4, amount=5000))
            assert held.json()["balance_after"] == 4000
            assert verdict.json()["decision"] == "ACK"
            assert next_transfer.json()["decision"] == "APPROVE"
            assert next_transfer.json()["balance_after"] == 0

    _run(scenario())


def test_analyst_legit_captures_hold_and_credits_internal_receiver(monkeypatch):
    def hold_first(*args, **kwargs):
        event = args[2]
        if event["seq"] == 2:
            return EngineResult("HOLD", ["ACCOUNT_TAKEOVER"], ["R-ATO-03"], False, {})
        return EngineResult("APPROVE", ["NONE"], [], False, {})

    monkeypatch.setattr(ledger.engine, "run_rules", hold_first)

    async def scenario():
        async with _client() as client:
            await _post(client, _start("legit", balance=5000))
            held = await _post(
                client, _transfer("legit", 2, amount=1000, rail="INTERNAL")
            )
            verdict = await _post(
                client,
                _event("legit", 3, "ANALYST_VERDICT", ref_seq=2, verdict="LEGIT"),
            )
            receiver_spend = await _post(
                client, _transfer("legit", 4, account_id="A-2", amount=1000)
            )
            assert held.json()["decision"] == "HOLD"
            assert verdict.json()["decision"] == "ACK"
            assert receiver_spend.json()["decision"] == "APPROVE"
            assert receiver_spend.json()["balance_after"] == 0

    _run(scenario())


def test_money_in_credits_frozen_account(monkeypatch):
    def freeze(*args, **kwargs):
        return EngineResult("DECLINE", ["ACCOUNT_TAKEOVER"], ["R-ATO-02"], True, {})

    monkeypatch.setattr(ledger.engine, "run_rules", freeze)

    async def scenario():
        async with _client() as client:
            await _post(client, _start("credit-frozen", balance=5000))
            declined = await _post(
                client, _transfer("credit-frozen", 2, amount=1000)
            )
            credit = await _post(
                client,
                _event(
                    "credit-frozen",
                    3,
                    "SALARY_CREDIT",
                    customer=_customer(),
                    account_id="A-1",
                    amount=2000,
                    source="Employer",
                ),
            )
            assert declined.json()["decision"] == "DECLINE"
            assert credit.json()["decision"] == "APPROVE"
            assert credit.json()["balance_after"] == 7000

    _run(scenario())


@pytest.mark.parametrize("event_type", ["BILL_PAY", "CARD_TXN", "MFS_CASHOUT"])
def test_validation_requires_type_specific_fields(event_type):
    async def scenario():
        async with _client() as client:
            await _post(client, _start(f"required-{event_type}"))
            response = await _post(
                client, _event(f"required-{event_type}", 2, event_type)
            )
            assert (response.status_code, response.json()) == (
                400,
                {"error": "MISSING_FIELD"},
            )

    _run(scenario())


def test_failed_ruleset_compilation_consumes_start_turn_and_keeps_default():
    async def scenario():
        async with _client() as client:
            start = _start("compile-failure")
            start["config"]["rules"]["version"] = "unsupported"
            response = await _post(client, start)
            assert (response.status_code, response.json()) == (
                422,
                {"error": "COMPILATION_FAILED"},
            )
            transfer = await _post(
                client, _transfer("compile-failure", 2, amount=1000)
            )
            assert transfer.status_code == 200
            assert transfer.json()["decision"] == "APPROVE"
            assert transfer.json()["balance_after"] == 9000

    _run(scenario())
