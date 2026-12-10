import unicodedata

from app.contracts import CompiledRule, EngineContext, EngineResult
from app.facts import get_fact_value
from app.keywords import BUILTIN_FACTS, FEATURES

_SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}
_MISSING = object()


def _json_type(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _json_equal(left: object, right: object) -> bool:
    if _json_type(left) != _json_type(right):
        return False
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _json_equal(a, b) for a, b in zip(left, right)
        )
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(
            _json_equal(left[key], right[key]) for key in left
        )
    return left == right


def _numeric(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _leaf_matches(condition: dict, actual: object) -> bool:
    fact_name = condition.get("fact")
    op = condition.get("op")
    expected = condition.get("value", _MISSING)
    if not isinstance(fact_name, str) or not isinstance(op, str):
        return False

    if op == "is_missing":
        return actual is _MISSING or actual is None
    if actual is _MISSING or actual is None:
        return False
    if expected is _MISSING:
        return False

    if op in {"eq", "neq"}:
        if _json_type(actual) != _json_type(expected):
            return False
        equal = _json_equal(actual, expected)
        return equal if op == "eq" else not equal
    if op in {"gt", "gte", "lt", "lte"}:
        if not _numeric(actual) or not _numeric(expected):
            return False
        if op == "gt":
            return actual > expected
        if op == "gte":
            return actual >= expected
        if op == "lt":
            return actual < expected
        return actual <= expected
    if op in {"in", "not_in"}:
        if not isinstance(expected, list):
            return False
        contains = any(_json_equal(actual, item) for item in expected)
        return contains if op == "in" else not contains
    if op == "contains_any":
        if not isinstance(actual, str) or not isinstance(expected, list):
            return False
        if not expected or any(not isinstance(item, str) for item in expected):
            return False
        haystack = unicodedata.normalize("NFC", actual).lower()
        return any(
            unicodedata.normalize("NFC", item).lower() in haystack
            for item in expected
        )
    return False


def _condition_matches(condition: object, event: dict, ctx: EngineContext) -> bool:
    if not isinstance(condition, dict):
        return False
    if set(condition) == {"all"}:
        children = condition["all"]
        return isinstance(children, list) and all(
            _condition_matches(child, event, ctx) for child in children
        )
    if set(condition) == {"any"}:
        children = condition["any"]
        return isinstance(children, list) and any(
            _condition_matches(child, event, ctx) for child in children
        )
    if set(condition) == {"not"}:
        return not _condition_matches(condition["not"], event, ctx)
    if not {"fact", "op"}.issubset(condition) or set(condition) - {
        "fact",
        "op",
        "value",
    }:
        return False

    fact_name = condition.get("fact")
    if not isinstance(fact_name, str):
        return False
    actual = get_fact_value(fact_name, event, ctx)
    return _leaf_matches(condition, actual)


def _read_fact_names(condition: object, result: list[str]) -> None:
    if not isinstance(condition, dict):
        return
    fact_name = condition.get("fact")
    if (
        isinstance(fact_name, str)
        and (fact_name in BUILTIN_FACTS or fact_name in FEATURES)
        and fact_name not in result
    ):
        result.append(fact_name)
    for key in ("all", "any"):
        children = condition.get(key)
        if isinstance(children, list):
            for child in children:
                _read_fact_names(child, result)
    if "not" in condition:
        _read_fact_names(condition["not"], result)


def combine(
    matched_rules: list[CompiledRule], default: dict
) -> tuple[str, list[str]]:
    if not matched_rules:
        return default["decision"], [default["reason"]]

    decision = max(
        (rule.decision for rule in matched_rules),
        key=lambda item: _SEVERITY[item],
    )
    reasons = []
    for rule in matched_rules:
        if rule.reason not in reasons:
            reasons.append(rule.reason)
    reasons = [reason for reason in reasons if reason != "NONE"] or ["NONE"]
    return decision, reasons


def run_rules(
    rules: list[CompiledRule],
    default: dict,
    event: dict,
    ctx: EngineContext,
) -> EngineResult:
    ordered = sorted(rules, key=lambda rule: (rule.priority, rule.id))
    fact_names: list[str] = []
    for rule in ordered:
        if rule.enabled:
            _read_fact_names(rule.when, fact_names)
    facts = {
        name: get_fact_value(name, event, ctx)
        for name in fact_names
    }

    matched = []
    matched_ids = []
    for rule in ordered:
        if not rule.enabled:
            continue
        if _condition_matches(rule.when, event, ctx):
            matched.append(rule)
            matched_ids.append(rule.id)
            if rule.stop:
                break

    decision, reason_codes = combine(matched, default)
    freeze_requested = any(
        rule.decision == "DECLINE" and rule.freeze for rule in matched
    )
    return EngineResult(
        decision=decision,
        reason_codes=reason_codes,
        matched_rules=matched_ids,
        freeze_requested=freeze_requested,
        facts=facts,
    )
