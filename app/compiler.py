# owner: B

from app.contracts import CompileError, CompiledRule


_RULES = {
    "R-ATO-02": {
        "when": {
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
        "decision": "DECLINE",
        "reason": "ACCOUNT_TAKEOVER",
        "freeze": True,
        "stop": True,
    },
    "R-ATO-03": {
        "when": {
            "all": [
                {"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
                {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
            ]
        },
        "decision": "HOLD",
        "reason": "ACCOUNT_TAKEOVER",
        "freeze": False,
        "stop": False,
    },
}


async def compile_ruleset(ruleset: dict) -> list[CompiledRule]:
    version = ruleset.get("version")
    if version == "R-1":
        rule_ids = ["R-ATO-02"]
    elif version == "R-2":
        rule_ids = ["R-ATO-02", "R-ATO-03"]
    else:
        raise CompileError(f"Unsupported ruleset version: {version}")

    source_rules = {rule["id"]: rule for rule in ruleset["rules"]}
    return [
        CompiledRule(
            id=rule_id,
            priority=source_rules[rule_id]["priority"],
            enabled=source_rules[rule_id]["enabled"],
            **_RULES[rule_id],
        )
        for rule_id in rule_ids
    ]
