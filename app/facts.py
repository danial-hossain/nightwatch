from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from app.contracts import EngineContext
from app.keywords import BUILTIN_FACTS, EVENT_FIELDS, FEATURES

OUT4 = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})
_INCOMING = frozenset({"SALARY_CREDIT", "REMITTANCE_IN"})
_DHAKA = timezone(timedelta(hours=6))


@dataclass(frozen=True)
class _Feature:
    event_types: frozenset[str]
    key: str
    window: Optional[int]
    metric: str
    include_current: bool = False
    value_path: Optional[str] = None
    filter_name: Optional[str] = None


def _register(
    specs: dict,
    names: tuple[str, ...],
    event_types: frozenset[str],
    key: str,
    window: Optional[int],
    metric: str,
    *,
    include_current: bool = False,
    value_path: Optional[str] = None,
    filter_name: Optional[str] = None,
) -> None:
    spec = _Feature(
        event_types=event_types,
        key=key,
        window=window,
        metric=metric,
        include_current=include_current,
        value_path=value_path,
        filter_name=filter_name,
    )
    for name in names:
        specs[name] = spec


def _make_feature_specs() -> dict[str, _Feature]:
    specs: dict[str, _Feature] = {}
    _register(specs, ("f.agents_90m",), frozenset({"MFS_CASHOUT"}), "account_id", 90, "distinct", include_current=True, value_path="agent_id")
    _register(specs, ("f.bills_20m",), frozenset({"BILL_PAY"}), "account_id", 20, "count")
    _register(specs, ("f.card_30m",), frozenset({"CARD_TXN"}), "card_id", 30, "count")
    _register(specs, ("f.card_cnt_5m",), frozenset({"CARD_TXN"}), "card_id", 5, "count")
    _register(specs, ("f.card_count_10m",), frozenset({"CARD_TXN"}), "card_id", 10, "count")
    _register(specs, ("f.card_max_120m",), frozenset({"CARD_TXN"}), "card_id", 120, "max", include_current=True)
    _register(specs, ("f.card_max_30m",), frozenset({"CARD_TXN"}), "card_id", 30, "max")
    _register(specs, ("f.card_txn_15m",), frozenset({"CARD_TXN"}), "card_id", 15, "count")
    _register(specs, ("f.cash_count_60m",), frozenset({"MFS_CASHOUT"}), "customer.id", 60, "count")
    _register(specs, ("f.cash_max_45m",), frozenset({"MFS_CASHOUT"}), "account_id", 45, "max")
    _register(specs, ("f.cashouts_10m",), frozenset({"MFS_CASHOUT"}), "account_id", 10, "count")
    _register(specs, ("f.cp_senders_30m",), frozenset({"TRANSFER"}), "counterparty.account_id", 30, "distinct", include_current=True, value_path="account_id")
    _register(specs, ("f.cust_amt_60m",), frozenset({"TRANSFER", "LOGIN"}), "customer.id", 60, "sum")
    _register(specs, ("f.dev_big_60m",), frozenset({"TRANSFER", "MFS_CASHOUT"}), "device_id", 60, "count", filter_name="big_amount")
    _register(specs, ("f.dev_fail_30m",), frozenset({"LOGIN"}), "device_id", 30, "count", filter_name="failed_login")
    _register(specs, ("f.dev_people_60m",), frozenset({"LOGIN", "TRANSFER"}), "device_id", 60, "distinct", value_path="customer.id")
    _register(specs, ("f.devices_60m",), frozenset({"LOGIN"}), "customer.id", 60, "distinct", value_path="device_id")
    _register(specs, ("f.failed_25m",), frozenset({"LOGIN"}), "customer.id", 25, "count", filter_name="failed_login")
    for window in (20, 30, 45, 60):
        _register(specs, (f"f.failed_logins_{window}m",), frozenset({"LOGIN"}), "customer.id", window, "count", filter_name="failed_login")
    _register(specs, ("f.last_memo",), frozenset({"TRANSFER"}), "account_id", None, "latest", value_path="memo")
    _register(specs, ("f.last_out_memo",), frozenset({"TRANSFER", "MFS_CASHOUT"}), "account_id", None, "latest", value_path="memo")
    _register(specs, ("f.last_reset_method",), frozenset({"PASSWORD_RESET"}), "customer.id", None, "latest", value_path="method")
    _register(specs, ("f.mins_since_device_change",), frozenset({"DEVICE_CHANGE"}), "customer.id", None, "minutes")
    _register(specs, ("f.mins_since_fail",), frozenset({"LOGIN"}), "customer.id", None, "minutes", filter_name="failed_login")
    _register(specs, ("f.mins_since_login",), frozenset({"LOGIN"}), "customer.id", None, "minutes", filter_name="successful_login")
    _register(specs, ("f.mins_since_out",), OUT4, "account_id", None, "minutes")
    _register(specs, ("f.mins_since_reset",), frozenset({"PASSWORD_RESET"}), "customer.id", None, "minutes")
    _register(specs, ("f.mins_since_sim_swap",), frozenset({"SIM_SWAP"}), "customer.id", None, "minutes")
    _register(specs, ("f.new_device",), frozenset({"DEVICE_CHANGE"}), "customer.id", None, "latest", value_path="new_device_id")
    _register(specs, ("f.out_cnt_60m",), OUT4, "account_id", 60, "count")
    for window in (10, 15, 20, 25, 30):
        _register(specs, (f"f.out_count_{window}m",), OUT4, "account_id", window, "count")
    _register(specs, ("f.out_new_sum_90m",), frozenset({"TRANSFER"}), "account_id", 90, "sum", filter_name="new_payee")
    _register(specs, ("f.out_sum_30m_inc",), OUT4, "account_id", 30, "sum", include_current=True)
    for window in (15, 30, 60, 90):
        _register(specs, (f"f.out_sum_{window}m",), OUT4, "account_id", window, "sum")
    _register(specs, ("f.payers_60m",), frozenset({"TRANSFER"}), "counterparty.account_id", 60, "distinct", value_path="account_id")
    _register(specs, ("f.senders_15m",), frozenset({"TRANSFER"}), "counterparty.account_id", 15, "distinct", include_current=True, value_path="account_id")
    _register(specs, ("f.senders_to_cp_60m",), frozenset({"TRANSFER"}), "counterparty.account_id", 60, "distinct", include_current=True, value_path="account_id")
    _register(specs, ("f.small_card_10m",), frozenset({"CARD_TXN"}), "card_id", 10, "count", filter_name="small_card")
    _register(specs, ("f.tr_max_60m",), frozenset({"TRANSFER"}), "account_id", 60, "max")
    return specs


_FEATURE_SPECS = _make_feature_specs()
if set(_FEATURE_SPECS) != set(FEATURES):
    raise RuntimeError("Feature definitions do not match the Rule Language keyword table")


def _get_path(value: dict, path: str) -> tuple[bool, object]:
    current: object = value
    for part in path.split("."):
        if not isinstance(current, dict) or part not in current:
            return False, None
        current = current[part]
    if current is None:
        return False, None
    return True, current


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


def _same_json_value(left: object, right: object) -> bool:
    if _json_type(left) != _json_type(right):
        return False
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _same_json_value(a, b) for a, b in zip(left, right)
        )
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(
            _same_json_value(left[key], right[key]) for key in left
        )
    return left == right


def _parse_ts(event: dict) -> Optional[datetime]:
    value = event.get("ts")
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(_DHAKA)


def _passes_filter(event: dict, filter_name: Optional[str]) -> bool:
    if filter_name is None:
        return True
    if filter_name == "failed_login":
        return event.get("success") is False
    if filter_name == "successful_login":
        return event.get("success") is True
    if filter_name == "big_amount":
        present, amount = _get_path(event, "amount")
        return present and isinstance(amount, int) and not isinstance(amount, bool) and amount >= 10000
    if filter_name == "small_card":
        present, amount = _get_path(event, "amount")
        return present and isinstance(amount, int) and not isinstance(amount, bool) and amount <= 100
    if filter_name == "new_payee":
        _, first_seen = _get_path(event, "counterparty.first_seen")
        return first_seen is None
    return False


def _matches_key(event: dict, spec: _Feature, current_key: object) -> bool:
    present, past_key = _get_path(event, spec.key)
    return present and _same_json_value(past_key, current_key)


def _in_window(event: dict, event_ts: datetime, window: Optional[int]) -> bool:
    past_ts = _parse_ts(event)
    if past_ts is None:
        return False
    seconds = (event_ts - past_ts).total_seconds()
    if seconds < 0:
        return False
    return window is None or seconds <= window * 60


def _feature_value(name: str, event: dict, ctx: EngineContext) -> object:
    spec = _FEATURE_SPECS[name]
    key_present, current_key = _get_path(event, spec.key)
    current_ts = _parse_ts(event)
    if not key_present or current_ts is None:
        return None

    qualifying: list[dict] = []
    for past in ctx.history:
        if past.get("type") not in spec.event_types:
            continue
        if not _matches_key(past, spec, current_key):
            continue
        if not _in_window(past, current_ts, spec.window):
            continue
        if not _passes_filter(past, spec.filter_name):
            continue
        qualifying.append(past)

    current_qualifies = (
        spec.include_current
        and event.get("type") in spec.event_types
        and _in_window(event, current_ts, spec.window)
        and _passes_filter(event, spec.filter_name)
    )
    if current_qualifies:
        qualifying.append(event)

    if spec.metric == "count":
        return len(qualifying)
    if spec.metric == "distinct":
        values: list[object] = []
        for candidate in qualifying:
            present, value = _get_path(candidate, spec.value_path or "")
            if present and not any(_same_json_value(value, existing) for existing in values):
                values.append(value)
        return len(values)
    if spec.metric in {"sum", "max"}:
        amounts = []
        for candidate in qualifying:
            present, amount = _get_path(candidate, "amount")
            if present and isinstance(amount, int) and not isinstance(amount, bool):
                amounts.append(amount)
        if spec.metric == "sum":
            return sum(amounts)
        return max(amounts) if amounts else None
    if spec.metric == "latest":
        if not qualifying:
            return None
        present, value = _get_path(qualifying[-1], spec.value_path or "")
        return value if present else None
    if spec.metric == "minutes":
        if not qualifying:
            return None
        past_ts = _parse_ts(qualifying[-1])
        if past_ts is None:
            return None
        return int((current_ts - past_ts).total_seconds() // 60)
    raise RuntimeError(f"Unknown feature metric: {spec.metric}")


def _builtin_value(name: str, event: dict, ctx: EngineContext) -> object:
    event_type = event.get("type")
    if name in {
        "account.balance",
        "txn.hour",
        "txn.amount_pct_of_monthly_avg",
    } and event_type not in OUT4:
        return None
    if name == "account.balance":
        return ctx.available_balance
    if name == "txn.hour":
        event_ts = _parse_ts(event)
        return event_ts.hour if event_ts is not None else None
    if name == "txn.geo_is_home":
        if event_type not in OUT4:
            return None
        geo_present, geo = _get_path(event, "geo")
        home_present, home = _get_path(event, "customer.home_geo")
        return geo == home if geo_present and home_present else None
    if name == "txn.amount_pct_of_monthly_avg":
        amount_present, amount = _get_path(event, "amount")
        average_present, average = _get_path(event, "customer.avg_monthly_out")
        if (
            not amount_present
            or not average_present
            or not isinstance(amount, int)
            or isinstance(amount, bool)
            or not isinstance(average, int)
            or isinstance(average, bool)
        ):
            return None
        return amount * 100 // max(1, average)
    if name.startswith("counterparty.") and event_type != "TRANSFER":
        return None
    if name == "counterparty.is_new":
        counterparty = event.get("counterparty")
        if not isinstance(counterparty, dict) or "first_seen" not in counterparty:
            return None
        return counterparty["first_seen"] is None
    if name == "counterparty.first_seen_days":
        present, first_seen = _get_path(event, "counterparty.first_seen")
        event_ts = _parse_ts(event)
        if not present or event_ts is None or not isinstance(first_seen, str):
            return None
        try:
            first_seen_date = date.fromisoformat(first_seen)
        except ValueError:
            return None
        return (event_ts.date() - first_seen_date).days
    if name == "counterparty.confirmed_fraud":
        present, account_id = _get_path(event, "counterparty.account_id")
        return account_id in ctx.fraud_payees if present else None
    if name == "counterparty.mins_since_beneficiary_add":
        cp_present, payee_id = _get_path(event, "counterparty.account_id")
        customer_present, customer_id = _get_path(event, "customer.id")
        event_ts = _parse_ts(event)
        if not cp_present or not customer_present or event_ts is None:
            return None
        matched = []
        for past in ctx.history:
            past_customer_present, past_customer = _get_path(past, "customer.id")
            past_payee_present, past_payee = _get_path(past, "beneficiary.account_id")
            if (
                past.get("type") == "BENEFICIARY_ADD"
                and past_customer_present
                and _same_json_value(past_customer, customer_id)
                and past_payee_present
                and _same_json_value(past_payee, payee_id)
                and _in_window(past, event_ts, None)
            ):
                matched.append(past)
        if not matched:
            return None
        past_ts = _parse_ts(matched[-1])
        return int((event_ts - past_ts).total_seconds() // 60) if past_ts else None
    return None


def get_fact_value(name: str, event: dict, ctx: EngineContext) -> object:
    """Return a known keyword's value, using None for missing or inapplicable facts."""
    if name in EVENT_FIELDS:
        present, value = _get_path(event, name.removeprefix("event."))
        return value if present else None
    if name in BUILTIN_FACTS:
        return _builtin_value(name, event, ctx)
    if name in FEATURES:
        return _feature_value(name, event, ctx)
    return None
