import json
import re
from datetime import date, datetime
from typing import Any


EVENT_FIELDS = {
    "ANALYST_VERDICT": ("ref_seq", "verdict"),
    "BENEFICIARY_ADD": ("customer", "beneficiary"),
    "BILL_PAY": ("customer", "account_id", "amount", "biller_category"),
    "CARD_TXN": (
        "customer",
        "account_id",
        "amount",
        "card_id",
        "merchant",
        "entry_mode",
    ),
    "DEVICE_CHANGE": ("customer", "old_device_id", "new_device_id"),
    "LOGIN": ("customer", "device_id", "geo", "success"),
    "MFS_CASHOUT": ("customer", "account_id", "amount", "agent_id", "geo"),
    "PASSWORD_RESET": ("customer", "device_id", "method"),
    "REMITTANCE_IN": ("customer", "account_id", "amount", "source_country"),
    "RULES_UPDATE": ("rules",),
    "SALARY_CREDIT": ("customer", "account_id", "amount", "source"),
    "SESSION_END": (),
    "SESSION_START": ("config",),
    "SIM_SWAP": ("customer",),
    "TRANSFER": (
        "customer",
        "account_id",
        "amount",
        "rail",
        "device_id",
        "geo",
        "counterparty",
    ),
}

MONEY_TYPES = {
    "BILL_PAY",
    "CARD_TXN",
    "MFS_CASHOUT",
    "REMITTANCE_IN",
    "SALARY_CREDIT",
    "TRANSFER",
}
RAILS = {"NPSB", "BEFTN", "RTGS", "INTERNAL"}
SEGMENTS = {"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"}
AGE_BANDS = {"18-25", "26-35", "36-45", "46-59", "60+"}
REASONS = {
    "ACCOUNT_TAKEOVER",
    "MULE_ACTIVITY",
    "SOCIAL_ENGINEERING_SCAM",
    "CARD_TESTING",
    "DORMANT_REACTIVATION",
    "NONE",
}
DECISIONS = {"APPROVE", "HOLD", "DECLINE"}
TIMESTAMP_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+06:00\Z")
DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")


def decode_body(body: bytes) -> tuple[dict[str, Any] | None, tuple[int, dict[str, str]] | None]:
    try:
        value = json.loads(body, parse_constant=_reject_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return None, (400, {"error": "MALFORMED_JSON"})
    if not isinstance(value, dict):
        return None, (400, {"error": "MALFORMED_JSON"})
    return value, None


def validate_event(event: dict[str, Any]) -> tuple[int, dict[str, str]] | None:
    for field in ("session_id", "seq", "type", "ts", "received_at"):
        if field not in event or event[field] is None:
            return _error("MISSING_FIELD")

    if not _nonempty_string(event["session_id"]):
        return _error("INVALID_FIELD")
    if not _positive_integer(event["seq"]):
        return _error("INVALID_FIELD")
    if not isinstance(event["type"], str):
        return _error("INVALID_FIELD")
    event_type = event["type"]
    if event_type not in EVENT_FIELDS:
        return _error("UNKNOWN_TYPE")
    if not _valid_timestamp(event["ts"]) or not _valid_timestamp(event["received_at"]):
        return _error("INVALID_FIELD")
    if datetime.fromisoformat(event["received_at"]) < datetime.fromisoformat(event["ts"]):
        return _error("INVALID_FIELD")
    if event_type == "SESSION_START" and event["seq"] != 1:
        return _error("INVALID_FIELD")

    for field in EVENT_FIELDS[event_type]:
        if field not in event or event[field] is None:
            return _error("MISSING_FIELD")

    if "customer" in EVENT_FIELDS[event_type]:
        customer_error = _validate_customer(event["customer"])
        if customer_error:
            return customer_error

    if event_type in MONEY_TYPES:
        if not _nonempty_string(event["account_id"]):
            return _error("INVALID_FIELD")
        if not _positive_integer(event["amount"]):
            return _error("INVALID_FIELD")

    if event_type == "TRANSFER":
        if not isinstance(event["rail"], str) or event["rail"] not in RAILS:
            return _error("INVALID_FIELD")
        if not _nonempty_string(event["device_id"]) or not _nonempty_string(event["geo"]):
            return _error("INVALID_FIELD")
        error = _validate_counterparty(event["counterparty"])
        if error:
            return error
        first_seen = event["counterparty"]["first_seen"]
        if first_seen is not None and date.fromisoformat(first_seen) > date.fromisoformat(
            event["ts"][:10]
        ):
            return _error("INVALID_FIELD")
        if (
            event["rail"] == "INTERNAL"
            and event["counterparty"]["account_id"] == event["account_id"]
        ):
            return _error("INVALID_FIELD")
        if "memo" in event and event["memo"] is not None and not isinstance(event["memo"], str):
            return _error("INVALID_FIELD")
    elif event_type == "MFS_CASHOUT":
        if not _nonempty_string(event["agent_id"]) or not _nonempty_string(event["geo"]):
            return _error("INVALID_FIELD")
        if "memo" in event and event["memo"] is not None and not isinstance(event["memo"], str):
            return _error("INVALID_FIELD")
    elif event_type == "CARD_TXN":
        if (
            not _nonempty_string(event["card_id"])
            or not isinstance(event["entry_mode"], str)
            or event["entry_mode"] not in {"ONLINE", "POS"}
        ):
            return _error("INVALID_FIELD")
        error = _validate_merchant(event["merchant"])
        if error:
            return error
    elif event_type == "BILL_PAY":
        if not _nonempty_string(event["biller_category"]):
            return _error("INVALID_FIELD")
    elif event_type == "SALARY_CREDIT":
        if not _nonempty_string(event["source"]):
            return _error("INVALID_FIELD")
    elif event_type == "REMITTANCE_IN":
        if not _nonempty_string(event["source_country"]):
            return _error("INVALID_FIELD")

    if event_type == "LOGIN":
        if not _nonempty_string(event["device_id"]) or not _nonempty_string(event["geo"]):
            return _error("INVALID_FIELD")
        if not isinstance(event["success"], bool):
            return _error("INVALID_FIELD")
    elif event_type == "DEVICE_CHANGE":
        if not _nonempty_string(event["old_device_id"]) or not _nonempty_string(
            event["new_device_id"]
        ):
            return _error("INVALID_FIELD")
    elif event_type == "PASSWORD_RESET":
        if not _nonempty_string(event["device_id"]) or not _nonempty_string(event["method"]):
            return _error("INVALID_FIELD")
    elif event_type == "ANALYST_VERDICT":
        if (
            not _positive_integer(event["ref_seq"])
            or event["ref_seq"] >= event["seq"]
            or not isinstance(event["verdict"], str)
            or event["verdict"] not in {"FRAUD", "LEGIT"}
        ):
            return _error("INVALID_FIELD")
    elif event_type == "BENEFICIARY_ADD":
        error = _validate_beneficiary(event["beneficiary"])
        if error:
            return error

    if event_type == "SESSION_START":
        error = _validate_config(event["config"])
        if error:
            return error
    elif event_type == "RULES_UPDATE":
        error = _validate_ruleset(event["rules"])
        if error:
            return error
    return None


def validate_account_references(
    event: dict[str, Any], accounts: dict[str, str]
) -> tuple[int, dict[str, str]] | None:
    if event["type"] not in MONEY_TYPES:
        return None
    if event["account_id"] not in accounts:
        return _error("UNKNOWN_ACCOUNT")
    if accounts[event["account_id"]] != event["customer"]["id"]:
        return _error("INVALID_FIELD")
    if (
        event["type"] == "TRANSFER"
        and event["rail"] == "INTERNAL"
        and event["counterparty"]["account_id"] not in accounts
    ):
        return _error("UNKNOWN_ACCOUNT")
    return None


def _validate_customer(customer: Any) -> tuple[int, dict[str, str]] | None:
    if customer is None:
        return None
    if not isinstance(customer, dict):
        return _error("INVALID_FIELD")
    required = (
        "id",
        "segment",
        "age_band",
        "account_age_days",
        "last_active_days",
        "avg_monthly_out",
        "home_geo",
    )
    if any(field not in customer or customer[field] is None for field in required):
        return _error("MISSING_FIELD")
    if not _nonempty_string(customer["id"]) or not _nonempty_string(customer["home_geo"]):
        return _error("INVALID_FIELD")
    if (
        not isinstance(customer["segment"], str)
        or customer["segment"] not in SEGMENTS
        or not isinstance(customer["age_band"], str)
        or customer["age_band"] not in AGE_BANDS
    ):
        return _error("INVALID_FIELD")
    for field in ("account_age_days", "last_active_days", "avg_monthly_out"):
        if not _nonnegative_integer(customer[field]):
            return _error("INVALID_FIELD")
    return None


def _validate_counterparty(value: Any) -> tuple[int, dict[str, str]] | None:
    if not isinstance(value, dict):
        return _error("INVALID_FIELD")
    required = ("account_id", "bank", "name", "first_seen")
    if any(field not in value for field in required):
        return _error("MISSING_FIELD")
    for field in ("account_id", "bank", "name"):
        if value[field] is None:
            return _error("MISSING_FIELD")
        if not _nonempty_string(value[field]):
            return _error("INVALID_FIELD")
    first_seen = value["first_seen"]
    if first_seen is not None and not _valid_date(first_seen):
        return _error("INVALID_FIELD")
    return None


def _validate_merchant(value: Any) -> tuple[int, dict[str, str]] | None:
    return _validate_string_fields(value, ("id", "category", "country"))


def _validate_beneficiary(value: Any) -> tuple[int, dict[str, str]] | None:
    return _validate_string_fields(value, ("account_id", "bank", "name"))


def _validate_string_fields(
    value: Any, fields: tuple[str, ...]
) -> tuple[int, dict[str, str]] | None:
    if not isinstance(value, dict):
        return _error("INVALID_FIELD")
    if any(field not in value or value[field] is None for field in fields):
        return _error("MISSING_FIELD")
    if any(not _nonempty_string(value[field]) for field in fields):
        return _error("INVALID_FIELD")
    return None


def _validate_config(config: Any) -> tuple[int, dict[str, str]] | None:
    if not isinstance(config, dict):
        return _error("INVALID_FIELD")
    fields = (
        "night_start",
        "night_end",
        "hold_capacity_per_hour",
        "gap_timeout_ms",
        "accounts",
        "rules",
    )
    if any(field not in config or config[field] is None for field in fields):
        return _error("MISSING_FIELD")
    if not _valid_timestamp(config["night_start"]) or not _valid_timestamp(config["night_end"]):
        return _error("INVALID_FIELD")
    if datetime.fromisoformat(config["night_end"]) <= datetime.fromisoformat(
        config["night_start"]
    ):
        return _error("INVALID_FIELD")
    if not _nonnegative_integer(config["hold_capacity_per_hour"]):
        return _error("INVALID_FIELD")
    if not _positive_integer(config["gap_timeout_ms"]):
        return _error("INVALID_FIELD")
    accounts = config["accounts"]
    if not isinstance(accounts, list):
        return _error("INVALID_FIELD")
    seen: set[str] = set()
    seen_customers: set[str] = set()
    for account in accounts:
        if not isinstance(account, dict):
            return _error("INVALID_FIELD")
        required = ("account_id", "customer_id", "balance")
        if any(field not in account or account[field] is None for field in required):
            return _error("MISSING_FIELD")
        if not _nonempty_string(account["account_id"]) or not _nonempty_string(
            account["customer_id"]
        ):
            return _error("INVALID_FIELD")
        if (
            not _nonnegative_integer(account["balance"])
            or account["account_id"] in seen
            or account["customer_id"] in seen_customers
        ):
            return _error("INVALID_FIELD")
        seen.add(account["account_id"])
        seen_customers.add(account["customer_id"])
    return _validate_ruleset(config["rules"])


def _validate_ruleset(ruleset: Any) -> tuple[int, dict[str, str]] | None:
    if not isinstance(ruleset, dict):
        return _error("INVALID_FIELD")
    if any(
        field not in ruleset or ruleset[field] is None
        for field in ("version", "default", "rules")
    ):
        return _error("MISSING_FIELD")
    if not _nonempty_string(ruleset["version"]):
        return _error("INVALID_FIELD")
    default = ruleset["default"]
    if not isinstance(default, dict):
        return _error("INVALID_FIELD")
    if any(field not in default or default[field] is None for field in ("decision", "reason")):
        return _error("MISSING_FIELD")
    if (
        not isinstance(default["decision"], str)
        or default["decision"] not in DECISIONS
        or not isinstance(default["reason"], str)
        or default["reason"] not in REASONS
    ):
        return _error("INVALID_FIELD")
    if not isinstance(ruleset["rules"], list):
        return _error("INVALID_FIELD")
    for rule in ruleset["rules"]:
        if not isinstance(rule, dict):
            return _error("INVALID_FIELD")
        required = ("id", "priority", "enabled", "text")
        if any(field not in rule or rule[field] is None for field in required):
            return _error("MISSING_FIELD")
        if (
            not _nonempty_string(rule["id"])
            or not _is_integer(rule["priority"])
            or not isinstance(rule["enabled"], bool)
            or not _nonempty_string(rule["text"])
        ):
            return _error("INVALID_FIELD")
    return None


def _valid_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not TIMESTAMP_PATTERN.fullmatch(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%S+06:00")
    except ValueError:
        return False
    return True


def _valid_date(value: Any) -> bool:
    if not isinstance(value, str) or not DATE_PATTERN.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


def _is_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _positive_integer(value: Any) -> bool:
    return _is_integer(value) and value > 0


def _nonnegative_integer(value: Any) -> bool:
    return _is_integer(value) and value >= 0


def _reject_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


def _error(code: str) -> tuple[int, dict[str, str]]:
    return 400, {"error": code}
