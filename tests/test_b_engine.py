from app.contracts import CompiledRule, EngineContext
from app.engine import combine, run_rules


def rule(rule_id, condition, *, priority=10, decision="DECLINE", reason="CARD_TESTING",
         enabled=True, stop=False, freeze=False):
    return CompiledRule(
        id=rule_id,
        priority=priority,
        enabled=enabled,
        when=condition,
        decision=decision,
        reason=reason,
        freeze=freeze,
        stop=stop,
    )


def evaluate(condition, event):
    return run_rules(
        [rule("r", condition)],
        {"decision": "APPROVE", "reason": "NONE"},
        event,
        EngineContext(history=[], available_balance=100, fraud_payees=set()),
    )


def test_missing_fact_is_false_for_neq_and_not_in():
    assert evaluate(
        {"fact": "event.absent", "op": "neq", "value": "x"}, {}
    ).matched_rules == []
    assert evaluate(
        {"fact": "event.absent", "op": "not_in", "value": ["x"]}, {}
    ).matched_rules == []


def test_boolean_and_number_are_different_json_types():
    for op in ("eq", "neq"):
        assert evaluate(
            {"fact": "event.amount", "op": op, "value": True}, {"amount": 1}
        ).matched_rules == []
        assert evaluate(
            {"fact": "event.success", "op": op, "value": 1}, {"success": True}
        ).matched_rules == []


def test_contains_any_normalizes_nfc_and_lowercases_both_sides():
    result = evaluate(
        {
            "fact": "event.memo",
            "op": "contains_any",
            "value": ["ÉCOLE", "irrelevant"],
        },
        {"memo": "e\u0301cole transfer"},
    )
    assert result.matched_rules == ["r"]


def test_conditions_grouping_and_empty_groups():
    assert evaluate({"all": []}, {}).matched_rules == ["r"]
    assert evaluate({"any": []}, {}).matched_rules == []
    assert evaluate({"not": {"fact": "event.x", "op": "eq", "value": 1}}, {}).matched_rules == [
        "r"
    ]


def test_rules_sort_skip_disabled_and_stop_after_match():
    rules = [
        rule("later", {"all": []}, priority=20, decision="APPROVE", reason="NONE"),
        rule("disabled", {"all": []}, priority=0, enabled=False),
        rule("z", {"all": []}, priority=10, decision="HOLD", reason="MULE_ACTIVITY"),
        rule(
            "a",
            {"all": []},
            priority=10,
            decision="DECLINE",
            reason="ACCOUNT_TAKEOVER",
            stop=True,
            freeze=True,
        ),
    ]
    result = run_rules(
        rules,
        {"decision": "APPROVE", "reason": "NONE"},
        {},
        EngineContext(history=[], available_balance=None, fraud_payees=set()),
    )
    assert result.matched_rules == ["a"]
    assert result.decision == "DECLINE"
    assert result.reason_codes == ["ACCOUNT_TAKEOVER"]
    assert result.freeze_requested is True


def test_combine_uses_most_severe_and_deduplicates_reasons_in_order():
    matched = [
        rule("first", {}, decision="HOLD", reason="MULE_ACTIVITY"),
        rule("second", {}, decision="DECLINE", reason="NONE"),
        rule("third", {}, decision="APPROVE", reason="CARD_TESTING"),
        rule("fourth", {}, decision="DECLINE", reason="MULE_ACTIVITY"),
    ]
    assert combine(matched, {"decision": "APPROVE", "reason": "NONE"}) == (
        "DECLINE",
        ["MULE_ACTIVITY", "CARD_TESTING"],
    )


def test_default_and_none_reason_fallback():
    assert combine([], {"decision": "HOLD", "reason": "NONE"}) == ("HOLD", ["NONE"])
    matched = [rule("none", {}, decision="APPROVE", reason="NONE")]
    assert combine(matched, {}) == ("APPROVE", ["NONE"])
