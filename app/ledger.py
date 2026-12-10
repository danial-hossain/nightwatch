import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app import engine
from app.contracts import EngineContext, EngineResult

if TYPE_CHECKING:
    from app.session import SessionState


MONEY_IN = {"SALARY_CREDIT", "REMITTANCE_IN"}
MONEY_OUT = {"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"}


@dataclass
class AccountState:
    customer_id: str
    balance: int
    frozen: bool = False


@dataclass
class OpenHold:
    account_id: str
    amount: int
    counterparty_id: str | None
    is_internal: bool


def is_money_event(event: dict[str, Any]) -> bool:
    return event["type"] in MONEY_IN or event["type"] in MONEY_OUT


async def process_money(state: "SessionState", event: dict[str, Any]) -> dict[str, Any]:
    event_type = event["type"]
    account_id = event["account_id"]
    account = state.accounts[account_id]
    amount = event["amount"]

    if event_type in MONEY_IN:
        account.balance += amount
        return {
            "decision": "APPROVE",
            "reason_codes": ["NONE"],
            "matched_rules": [],
            "actions": [],
            "balance_after": account.balance,
            "facts": {},
            "explanation": "APPROVE: money credited.",
        }

    available_balance = account.balance
    if account.frozen:
        decision = "DECLINE"
        reason_codes = ["ACCOUNT_FROZEN"]
        matched_rules: list[str] = []
        actions: list[dict[str, str]] = []
        facts: dict[str, Any] = {}
        explanation = "DECLINE: account is frozen."
    elif available_balance < amount:
        decision = "DECLINE"
        reason_codes = ["INSUFFICIENT_FUNDS"]
        matched_rules = []
        actions = []
        facts = {}
        explanation = "DECLINE: available balance is lower than the amount."
    else:
        result: EngineResult = engine.run_rules(
            state.live_rules,
            state.live_default,
            event,
            EngineContext(
                history=state.history,
                available_balance=available_balance,
                fraud_payees=state.fraud_payees,
            ),
        )
        decision = result.decision
        reason_codes = list(result.reason_codes)
        matched_rules = list(result.matched_rules)
        facts = dict(result.facts)
        explanation = _explanation(decision, reason_codes, matched_rules, facts)

        hour = event["ts"][:13]
        if (
            decision == "HOLD"
            and state.holds_by_hour.get(hour, 0) >= state.hold_capacity_per_hour
        ):
            decision = "APPROVE"
            reason_codes = ["HOLD_CAPACITY_EXCEEDED"]
            explanation = (
                "APPROVE: hold capacity was exceeded; matched rules "
                f"{', '.join(matched_rules) or 'none'}."
            )

        if decision == "DECLINE" and result.freeze_requested:
            actions = [{"type": "FREEZE", "account_id": account_id}]
            account.frozen = True
        else:
            actions = []

        if decision == "APPROVE":
            account.balance -= amount
            _credit_internal_receiver(state, event)
        elif decision == "HOLD":
            account.balance -= amount
            state.holds_by_hour[hour] = state.holds_by_hour.get(hour, 0) + 1
            counterparty_id = (
                event["counterparty"]["account_id"] if event_type == "TRANSFER" else None
            )
            state.open_holds[event["seq"]] = OpenHold(
                account_id=account_id,
                amount=amount,
                counterparty_id=counterparty_id,
                is_internal=event_type == "TRANSFER" and event["rail"] == "INTERNAL",
            )

    return {
        "decision": decision,
        "reason_codes": reason_codes,
        "matched_rules": matched_rules,
        "actions": actions,
        "balance_after": account.balance,
        "facts": facts,
        "explanation": explanation,
    }


def apply_verdict(state: "SessionState", event: dict[str, Any]) -> None:
    ref_seq = event["ref_seq"]
    verdict = event["verdict"]
    hold = state.open_holds.get(ref_seq)
    if hold is not None:
        if verdict == "FRAUD":
            state.accounts[hold.account_id].balance += hold.amount
        elif hold.is_internal and hold.counterparty_id is not None:
            state.accounts[hold.counterparty_id].balance += hold.amount
        del state.open_holds[ref_seq]

    if verdict == "FRAUD":
        referred = state.records.get(ref_seq)
        if referred is not None and referred.event["type"] == "TRANSFER":
            state.fraud_payees.add(referred.event["counterparty"]["account_id"])


def _credit_internal_receiver(state: "SessionState", event: dict[str, Any]) -> None:
    if event["type"] == "TRANSFER" and event["rail"] == "INTERNAL":
        receiver_id = event["counterparty"]["account_id"]
        state.accounts[receiver_id].balance += event["amount"]


def _explanation(
    decision: str,
    reason_codes: list[str],
    matched_rules: list[str],
    facts: dict[str, Any],
) -> str:
    if matched_rules:
        source = f"by {', '.join(matched_rules)}"
    else:
        source = "by the ruleset default"
    reason = ", ".join(reason_codes)
    rendered_facts = ", ".join(
        f"{name}={json.dumps(value, ensure_ascii=False, separators=(',', ':'))}"
        for name, value in facts.items()
    )
    return f"{decision} {source} ({reason}); facts: {rendered_facts or 'none'}."
