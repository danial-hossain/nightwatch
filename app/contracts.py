from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class CompiledRule:
    id: str
    priority: int
    enabled: bool
    when: dict
    decision: str
    reason: str
    freeze: bool
    stop: bool


@dataclass
class EngineContext:
    history: list
    available_balance: Optional[int]
    fraud_payees: set


@dataclass
class EngineResult:
    decision: str
    reason_codes: list
    matched_rules: list
    freeze_requested: bool
    facts: dict


class CompileError(Exception):
    pass
