# owner: B

from app.contracts import CompiledRule, EngineContext, EngineResult


def run_rules(
    rules: list[CompiledRule],
    default: dict,
    event: dict,
    ctx: EngineContext,
) -> EngineResult:
    return EngineResult(default["decision"], [default["reason"]], [], False, {})
