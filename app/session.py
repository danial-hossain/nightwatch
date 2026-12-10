import asyncio
import json
import sys
import time
from dataclasses import dataclass, field
from typing import Any

from app import compiler
from app.contracts import CompileError, CompiledRule
from app.ledger import (
    MONEY_OUT,
    AccountState,
    OpenHold,
    apply_verdict,
    is_money_event,
    process_money,
)
from app.validation import validate_account_references, validate_event


Response = tuple[int, dict[str, Any]]
REQUEST_BUDGET_SECONDS = 7.5
RESPONSE_MARGIN_SECONDS = 0.5


@dataclass
class RequestRecord:
    event: dict[str, Any]
    payload: str
    future: asyncio.Future[Response]
    waiting_at: float
    deadline: float
    processing: bool = False
    response: Response | None = None


@dataclass
class PendingRuleset:
    seq: int
    event_type: str
    default: dict[str, str]
    task: asyncio.Task[list[CompiledRule]]


@dataclass
class SessionState:
    session_id: str
    config: dict[str, Any]
    accounts: dict[str, AccountState]
    hold_capacity_per_hour: int
    gap_timeout: float
    live_rules: list[CompiledRule] = field(default_factory=list)
    live_default: dict[str, str] = field(default_factory=dict)
    pending_rulesets: list[PendingRuleset] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    fraud_payees: set[str] = field(default_factory=set)
    open_holds: dict[int, OpenHold] = field(default_factory=dict)
    holds_by_hour: dict[str, int] = field(default_factory=dict)
    expected_seq: int = 1
    given_up: set[int] = field(default_factory=set)
    records: dict[int, RequestRecord] = field(default_factory=dict)
    gap_started_at: float | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    driver: asyncio.Task[None] | None = None

    @classmethod
    def from_start(cls, event: dict[str, Any]) -> "SessionState":
        config = event["config"]
        ruleset = config["rules"]
        accounts = {
            entry["account_id"]: AccountState(
                customer_id=entry["customer_id"],
                balance=entry["balance"],
            )
            for entry in config["accounts"]
        }
        return cls(
            session_id=event["session_id"],
            config=config,
            accounts=accounts,
            hold_capacity_per_hour=config["hold_capacity_per_hour"],
            gap_timeout=config["gap_timeout_ms"] / 1000,
            live_default=dict(ruleset["default"]),
        )


class SessionManager:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionState] = {}
        self._registry_lock = asyncio.Lock()

    async def handle(self, event: dict[str, Any]) -> Response:
        deadline = asyncio.get_running_loop().time() + REQUEST_BUDGET_SECONDS
        duplicate = await self._find_duplicate(event)
        if duplicate is not None:
            return duplicate

        validation_error = validate_event(event)
        if validation_error is not None:
            return validation_error

        session_id = event["session_id"]
        state = self._sessions.get(session_id)
        if state is None and event["type"] == "SESSION_START":
            state = SessionState.from_start(event)
            self._sessions[session_id] = state
        if state is None:
            return 400, {"error": "UNKNOWN_SESSION"}

        account_error = validate_account_references(
            event,
            {account_id: account.customer_id for account_id, account in state.accounts.items()},
        )
        if account_error is not None:
            return account_error

        payload = _payload_without_received_at(event)
        async with state.lock:
            existing = state.records.get(event["seq"])
            if existing is not None:
                if existing.payload != payload:
                    return 409, {"error": "PAYLOAD_MISMATCH"}
                future = existing.future
            else:
                now = time.monotonic()
                if (
                    state.gap_started_at is not None
                    and state.expected_seq not in state.records
                    and now - state.gap_started_at >= state.gap_timeout
                ):
                    state.given_up.add(state.expected_seq)
                    state.expected_seq += 1
                    state.gap_started_at = None
                    state.changed.set()
                if event["seq"] < state.expected_seq:
                    return 409, {"error": "STALE_SEQ"}
                loop = asyncio.get_running_loop()
                record = RequestRecord(
                    event=event,
                    payload=payload,
                    future=loop.create_future(),
                    waiting_at=now,
                    deadline=deadline,
                )
                state.records[event["seq"]] = record
                future = record.future
                if event["seq"] > state.expected_seq and state.gap_started_at is None:
                    state.gap_started_at = min(
                        pending.waiting_at
                        for seq, pending in state.records.items()
                        if seq > state.expected_seq
                    )
                state.changed.set()
                if state.driver is None or state.driver.done():
                    state.driver = asyncio.create_task(self._drive(state))
        return await asyncio.shield(future)

    async def _find_duplicate(self, event: dict[str, Any]) -> Response | None:
        session_id = event.get("session_id")
        seq = event.get("seq")
        if (
            not isinstance(session_id, str)
            or not isinstance(seq, int)
            or isinstance(seq, bool)
            or seq <= 0
        ):
            return None
        async with self._registry_lock:
            state = self._sessions.get(session_id)
        if state is None:
            return None
        async with state.lock:
            record = state.records.get(seq)
            if record is not None and record.payload != _payload_without_received_at(event):
                return 409, {"error": "PAYLOAD_MISMATCH"}
            if record is not None:
                future = record.future
            elif seq < state.expected_seq:
                return 409, {"error": "STALE_SEQ"}
            else:
                return None
        return await asyncio.shield(future)

    async def _drive(self, state: SessionState) -> None:
        while True:
            record: RequestRecord | None = None
            wait_event: asyncio.Event | None = None
            wait_timeout: float | None = None
            async with state.lock:
                record = state.records.get(state.expected_seq)
                if record is not None:
                    record.processing = True
                else:
                    later = [
                        pending
                        for seq, pending in state.records.items()
                        if seq > state.expected_seq
                    ]
                    if not later:
                        state.gap_started_at = None
                        state.driver = None
                        return
                    if state.gap_started_at is None:
                        state.gap_started_at = min(item.waiting_at for item in later)
                    wait_timeout = state.gap_timeout - (
                        time.monotonic() - state.gap_started_at
                    )
                    if wait_timeout <= 0:
                        state.given_up.add(state.expected_seq)
                        state.expected_seq += 1
                        state.gap_started_at = None
                        state.changed.set()
                        continue
                    state.changed.clear()
                    wait_event = state.changed

            if record is not None:
                response = await self._process(state, record.event, record.deadline)
                async with state.lock:
                    record.response = response
                    record.future.set_result(response)
                    state.history.append(record.event)
                    state.expected_seq += 1
                    state.gap_started_at = None
                    state.changed.set()
                continue

            assert wait_event is not None and wait_timeout is not None
            try:
                await asyncio.wait_for(wait_event.wait(), timeout=wait_timeout)
            except TimeoutError:
                pass

    async def _process(
        self, state: SessionState, event: dict[str, Any], deadline: float
    ) -> Response:
        event_type = event["type"]
        if event_type == "SESSION_START":
            return self._queue_ruleset(state, event, event["config"]["rules"])

        if event_type == "RULES_UPDATE":
            return self._queue_ruleset(state, event, event["rules"])

        if event_type == "ANALYST_VERDICT":
            apply_verdict(state, event)
            return _ack()

        if event_type == "SESSION_END":
            return _ack()

        if is_money_event(event):
            account = state.accounts[event["account_id"]]
            if (
                event_type in MONEY_OUT
                and not account.frozen
                and account.balance >= event["amount"]
            ):
                await self._apply_pending_rulesets(state, deadline)
            return 200, await process_money(state, event)
        return _ack()

    def _queue_ruleset(
        self, state: SessionState, event: dict[str, Any], ruleset: dict[str, Any]
    ) -> Response:
        task = asyncio.create_task(compiler.compile_ruleset(ruleset))
        seq = event["seq"]
        task.add_done_callback(
            lambda completed, seq=seq: _observe_compile_exception(completed, seq)
        )
        state.pending_rulesets.append(
            PendingRuleset(
                seq=event["seq"],
                event_type=event["type"],
                default=dict(ruleset["default"]),
                task=task,
            )
        )
        return _ack()

    async def _apply_pending_rulesets(
        self, state: SessionState, deadline: float
    ) -> None:
        loop = asyncio.get_running_loop()
        while state.pending_rulesets:
            pending = state.pending_rulesets[0]
            try:
                if pending.task.done():
                    rules = pending.task.result()
                else:
                    remaining = (
                        deadline - loop.time() - RESPONSE_MARGIN_SECONDS
                    )
                    if remaining <= 0:
                        exception = TimeoutError(
                            "compile wait exceeded request budget"
                        )
                        print(
                            f"Ruleset compilation at seq {pending.seq} timed out: "
                            f"{type(exception).__name__}: {exception}",
                            file=sys.stderr,
                            flush=True,
                        )
                        return
                    try:
                        rules = await asyncio.wait_for(
                            asyncio.shield(pending.task), timeout=remaining
                        )
                    except TimeoutError as exc:
                        if pending.task.done():
                            pending.task.result()
                        print(
                            f"Ruleset compilation at seq {pending.seq} timed out: "
                            f"{type(exc).__name__}: "
                            f"{str(exc) or 'request wait budget exhausted'}",
                            file=sys.stderr,
                            flush=True,
                        )
                        return
            except CompileError as exc:
                print(
                    f"Ruleset compilation at seq {pending.seq} failed: "
                    f"{type(exc).__name__}: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                self._apply_compile_failure(state, pending)
                state.pending_rulesets.pop(0)
                continue
            except TimeoutError as exc:
                print(
                    f"Ruleset compilation at seq {pending.seq} failed: "
                    f"{type(exc).__name__}: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
                raise
            else:
                state.live_rules = rules
                state.live_default = pending.default
            state.pending_rulesets.pop(0)

    @staticmethod
    def _apply_compile_failure(
        state: SessionState, pending: PendingRuleset
    ) -> None:
        if pending.event_type == "SESSION_START":
            state.live_rules = []
            state.live_default = pending.default


def _payload_without_received_at(event: dict[str, Any]) -> str:
    payload = {key: value for key, value in event.items() if key != "received_at"}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _ack() -> Response:
    return 200, {
        "decision": "ACK",
        "reason_codes": ["NONE"],
        "matched_rules": [],
        "actions": [],
    }


def _observe_compile_exception(
    task: asyncio.Task[list[CompiledRule]], seq: int
) -> None:
    if task.cancelled():
        return
    exception = task.exception()
    if exception is not None:
        print(
            f"Ruleset compilation at seq {seq} failed: "
            f"{type(exception).__name__}: {exception}",
            file=sys.stderr,
            flush=True,
        )


session_manager = SessionManager()
