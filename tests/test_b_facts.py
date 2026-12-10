from datetime import datetime, timedelta, timezone

import pytest

from app.contracts import EngineContext
from app.facts import FEATURES, get_fact_value

TZ = timezone(timedelta(hours=6))
NOW = datetime(2026, 12, 10, 23, 0, tzinfo=TZ)


def event(kind, minutes_ago=0, **changes):
    value = {
        "type": kind,
        "ts": (NOW - timedelta(minutes=minutes_ago)).isoformat(),
        "account_id": "A",
        "amount": 100,
        "customer": {"id": "C", "avg_monthly_out": 1000, "home_geo": "Rajshahi"},
        "geo": "Rajshahi",
        "device_id": "D",
        "card_id": "K",
        "agent_id": "G",
        "success": True,
        "counterparty": {"account_id": "P", "first_seen": "2026-12-01"},
        "beneficiary": {"account_id": "P"},
        "memo": "memo",
        "method": "SMS_OTP",
        "new_device_id": "D-new",
    }
    value.update(changes)
    return value


def context(history):
    return EngineContext(history=history, available_balance=12345, fraud_payees={"P"})


@pytest.fixture
def history():
    events = [
        event("LOGIN", 60, device_id="D1", success=False, amount=None),
        event("LOGIN", 30, device_id="D2", success=False, amount=None),
        event("LOGIN", 10, device_id="D3", success=True, amount=None),
        event("DEVICE_CHANGE", 45),
        event("SIM_SWAP", 59),
        event("PASSWORD_RESET", 70, method="SMS"),
        event("BENEFICIARY_ADD", 5),
        event("TRANSFER", 90, amount=1000, memo="old", counterparty={"account_id": "P", "first_seen": None}),
        event("TRANSFER", 60, amount=20000, memo="new"),
        event("TRANSFER", 30, amount=15000, memo="latest", counterparty={"account_id": "P", "first_seen": None}),
        event("MFS_CASHOUT", 45, amount=13000, memo="cash"),
        event("CARD_TXN", 30, amount=50),
        event("CARD_TXN", 15, amount=500),
        event("BILL_PAY", 10, amount=200),
    ]
    return sorted(events, key=lambda item: item["ts"])


def test_all_keyword_features_against_hand_built_history(history):
    current = event(
        "TRANSFER",
        amount=50000,
        memo="current",
        counterparty={"account_id": "P", "first_seen": None},
    )
    expected = {
        "f.agents_90m": 1,
        "f.bills_20m": 1,
        "f.card_30m": 2,
        "f.card_cnt_5m": 0,
        "f.card_count_10m": 0,
        "f.card_max_120m": 500,
        "f.card_max_30m": 500,
        "f.card_txn_15m": 1,
        "f.cash_count_60m": 1,
        "f.cash_max_45m": 13000,
        "f.cashouts_10m": 0,
        "f.cp_senders_30m": 1,
        "f.cust_amt_60m": 35000,
        "f.dev_big_60m": 3,
        "f.dev_fail_30m": 0,
        "f.dev_people_60m": 1,
        "f.devices_60m": 3,
        "f.failed_25m": 0,
        "f.failed_logins_20m": 0,
        "f.failed_logins_30m": 1,
        "f.failed_logins_45m": 1,
        "f.failed_logins_60m": 2,
        "f.last_memo": "latest",
        "f.last_out_memo": "latest",
        "f.last_reset_method": "SMS",
        "f.mins_since_device_change": 45,
        "f.mins_since_fail": 30,
        "f.mins_since_login": 10,
        "f.mins_since_out": 10,
        "f.mins_since_reset": 70,
        "f.mins_since_sim_swap": 59,
        "f.new_device": "D-new",
        "f.out_cnt_60m": 6,
        "f.out_count_10m": 1,
        "f.out_count_15m": 2,
        "f.out_count_20m": 2,
        "f.out_count_25m": 2,
        "f.out_count_30m": 4,
        "f.out_new_sum_90m": 16000,
        "f.out_sum_30m_inc": 65750,
        "f.out_sum_15m": 700,
        "f.out_sum_30m": 15750,
        "f.out_sum_60m": 48750,
        "f.out_sum_90m": 49750,
        "f.payers_60m": 1,
        "f.senders_15m": 1,
        "f.senders_to_cp_60m": 1,
        "f.small_card_10m": 0,
        "f.tr_max_60m": 20000,
    }
    assert set(FEATURES) == set(expected)
    actual = {
        name: get_fact_value(name, current, context(history))
        for name in FEATURES
    }
    assert actual == expected


def test_feature_missing_when_current_key_is_absent(history):
    current = {"type": "TRANSFER", "ts": NOW.isoformat()}
    assert all(
        get_fact_value(name, current, context(history)) is None
        for name in FEATURES
    )


def test_window_edges_and_current_event_inclusion(history):
    current = event("MFS_CASHOUT", amount=17000)
    assert get_fact_value("f.cashouts_10m", current, context(history)) == 0
    assert get_fact_value("f.agents_90m", current, context(history)) == 1
    assert get_fact_value("f.cash_max_45m", current, context(history)) == 13000


def test_distinct_values_keep_different_json_types(history):
    history.append(event("MFS_CASHOUT", 20, agent_id=1))
    history.append(event("MFS_CASHOUT", 10, agent_id=True))
    current = event("MFS_CASHOUT", agent_id="G")
    assert get_fact_value("f.agents_90m", current, context(history)) == 3


def test_builtin_fact_applicability_and_values(history):
    current = event(
        "TRANSFER",
        amount=250,
        customer={"id": "C", "avg_monthly_out": 100, "home_geo": "Rajshahi"},
    )
    ctx = context(history)
    assert get_fact_value("account.balance", current, ctx) == 12345
    assert get_fact_value("txn.hour", current, ctx) == 23
    assert get_fact_value("txn.geo_is_home", current, ctx) is True
    assert get_fact_value("txn.amount_pct_of_monthly_avg", current, ctx) == 250
    assert get_fact_value("counterparty.is_new", current, ctx) is False
    assert get_fact_value("counterparty.first_seen_days", current, ctx) == 9
    assert get_fact_value("counterparty.confirmed_fraud", current, ctx) is True
    assert get_fact_value("account.balance", event("LOGIN"), ctx) is None
    assert get_fact_value("counterparty.is_new", event("CARD_TXN"), ctx) is None


def test_beneficiary_feature_matches_payee_and_is_only_earlier(history):
    current = event(
        "TRANSFER",
        counterparty={"account_id": "P", "first_seen": None},
    )
    assert get_fact_value(
        "counterparty.mins_since_beneficiary_add", current, context(history)
    ) == 5
    current["counterparty"]["account_id"] = "other"
    assert get_fact_value(
        "counterparty.mins_since_beneficiary_add", current, context(history)
    ) is None


def test_device_failure_count_uses_matching_device(history):
    history.append(event("LOGIN", 8, device_id="D", success=False, amount=None))
    current = event("TRANSFER", device_id="D")
    assert get_fact_value("f.dev_fail_30m", current, context(history)) == 1


def test_unknown_feature_and_missing_memo_are_missing(history):
    current = event("TRANSFER")
    assert get_fact_value("f.out_count_40m", current, context(history)) is None
    history.append(event("TRANSFER", 1, memo=None))
    assert get_fact_value("f.last_memo", current, context(history)) is None
