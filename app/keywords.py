"""The complete Rule Language 1.7 keyword table."""

EVENT_FIELDS = {
    "event.type": "The current event type.",
    "event.amount": "Whole-Taka amount on money events.",
    "event.account_id": "The customer's own account on money events.",
    "event.customer.id": "The customer identifier.",
    "event.customer.segment": "Customer segment: STUDENT, SALARIED, BUSINESS, ELDERLY, EXPAT_FAMILY or GENERAL.",
    "event.customer.age_band": "Customer age band: 18-25, 26-35, 36-45, 46-59 or 60+.",
    "event.customer.account_age_days": "Days since the customer's account was opened.",
    "event.customer.last_active_days": "Days since the customer was last active before tonight.",
    "event.customer.avg_monthly_out": "Average monthly outgoing amount in Taka.",
    "event.customer.home_geo": "The customer's usual city or district.",
    "event.geo": "Where the event was made.",
    "event.device_id": "Device used for the event.",
    "event.rail": "Transfer rail: NPSB, BEFTN, RTGS or INTERNAL.",
    "event.memo": "Free text written on a transfer or MFS cash-out.",
    "event.counterparty.account_id": "Payee account on a transfer.",
    "event.counterparty.bank": "Payee bank on a transfer.",
    "event.counterparty.name": "Payee name on a transfer.",
    "event.counterparty.first_seen": "Date the customer first paid this payee, or null.",
    "event.agent_id": "MFS cash-out agent.",
    "event.card_id": "Card used for a card payment.",
    "event.merchant.id": "Merchant identifier on a card payment.",
    "event.merchant.category": "What the card-payment merchant sells.",
    "event.merchant.country": "Country of the card-payment merchant.",
    "event.entry_mode": "Card entry mode: ONLINE or POS.",
    "event.biller_category": "Kind of bill paid.",
    "event.source": "Who paid the salary.",
    "event.source_country": "Country a remittance came from.",
    "event.success": "Whether a login succeeded.",
    "event.old_device_id": "Device used before a device change.",
    "event.new_device_id": "Device used after a device change.",
    "event.method": "Password-reset method.",
    "event.beneficiary.account_id": "Account saved as a beneficiary.",
    "event.beneficiary.bank": "Bank of the saved beneficiary.",
    "event.beneficiary.name": "Name of the saved beneficiary.",
    "event.ref_seq": "Sequence number of the event an analyst verdict concerns.",
    "event.verdict": "Analyst verdict: FRAUD or LEGIT.",
}

EVENT_TYPES = {
    "LOGIN": "Customer login attempt on a device and from a place, with success showing whether it worked.",
    "DEVICE_CHANGE": "Customer moved the account from an old device to a new device.",
    "SIM_SWAP": "Customer's SIM card was replaced.",
    "PASSWORD_RESET": "Customer's password was reset using a method such as SMS_OTP or CALL_CENTER.",
    "BENEFICIARY_ADD": "Customer saved a new payee as a beneficiary.",
    "TRANSFER": "Money sent from the customer's account to a payee account over a rail.",
    "MFS_CASHOUT": "Money taken from the customer's account through a mobile financial services agent.",
    "CARD_TXN": "Customer paid a merchant using a card, online or at a point of sale.",
    "BILL_PAY": "A bill was paid from the customer's account.",
    "SALARY_CREDIT": "Salary was paid into the customer's account.",
    "REMITTANCE_IN": "Money was sent into the customer's account from abroad.",
    "ANALYST_VERDICT": "Analyst's FRAUD or LEGIT verdict on an earlier event.",
}

BUILTIN_FACTS = {
    "account.balance": "Available balance immediately before this money-out event.",
    "txn.hour": "Hour in Dhaka when this money-out event happened.",
    "txn.geo_is_home": "Whether this money-out event's geo exactly equals customer.home_geo.",
    "txn.amount_pct_of_monthly_avg": "Floor of amount times 100 divided by max(1, avg_monthly_out), on money-out events.",
    "counterparty.is_new": "Whether this transfer's counterparty.first_seen is null.",
    "counterparty.first_seen_days": "Dhaka calendar days from counterparty.first_seen to this transfer's date; missing if first_seen is null.",
    "counterparty.confirmed_fraud": "Whether analysts confirmed this transfer's payee as a fraudster.",
    "counterparty.mins_since_beneficiary_add": "Full minutes since the latest earlier matching beneficiary add for this transfer's payee.",
}

FEATURES = {
    "f.agents_90m": "Distinct agent_id values among earlier MFS_CASHOUT events for the same account_id in [t-90m,t]; the current event also counts if it qualifies; 0 if none.",
    "f.bills_20m": "Count of earlier BILL_PAY events for the same account_id in [t-20m,t]; the current event does not count; 0 if none.",
    "f.card_30m": "Count of earlier CARD_TXN events for the same card_id in [t-30m,t]; the current event does not count; 0 if none.",
    "f.card_cnt_5m": "Count of earlier CARD_TXN events for the same card_id in [t-5m,t]; the current event does not count; 0 if none.",
    "f.card_count_10m": "Count of earlier CARD_TXN events for the same card_id in [t-10m,t]; the current event does not count; 0 if none.",
    "f.card_max_120m": "Largest amount among earlier CARD_TXN events for the same card_id in [t-120m,t], also counting the current event if it qualifies; missing if none.",
    "f.card_max_30m": "Largest amount among earlier CARD_TXN events for the same card_id in [t-30m,t]; the current event does not count; missing if none.",
    "f.card_txn_15m": "Count of earlier CARD_TXN events for the same card_id in [t-15m,t]; the current event does not count; 0 if none.",
    "f.cash_count_60m": "Count of earlier MFS_CASHOUT events for the same customer.id in [t-60m,t]; the current event does not count; 0 if none.",
    "f.cash_max_45m": "Largest amount among earlier MFS_CASHOUT events for the same account_id in [t-45m,t]; the current event does not count; missing if none.",
    "f.cashouts_10m": "Count of earlier MFS_CASHOUT events for the same account_id in [t-10m,t]; the current event does not count; 0 if none.",
    "f.cp_senders_30m": "Distinct account_id values among earlier TRANSFER events to the same counterparty.account_id in [t-30m,t], also counting the current event if it qualifies; 0 if none.",
    "f.cust_amt_60m": "Sum of amount on earlier TRANSFER or LOGIN events for the same customer.id in [t-60m,t]; events without amount are skipped and the current event does not count; 0 if none.",
    "f.dev_big_60m": "Count of earlier TRANSFER or MFS_CASHOUT events for the same device_id with amount >= 10000 in [t-60m,t]; the current event does not count; 0 if none.",
    "f.dev_fail_30m": "Count of earlier LOGIN events for the same device_id with success false in [t-30m,t]; the current event does not count; 0 if none.",
    "f.dev_people_60m": "Distinct customer.id values among earlier LOGIN or TRANSFER events for the same device_id in [t-60m,t]; the current event does not count; 0 if none.",
    "f.devices_60m": "Distinct device_id values among earlier LOGIN events for the same customer.id in [t-60m,t]; the current event does not count; 0 if none.",
    "f.failed_25m": "Count of earlier LOGIN events for the same customer.id with success false in [t-25m,t]; the current event does not count; 0 if none.",
    "f.last_memo": "memo from the latest earlier TRANSFER for the same account_id; missing if there is no such event or it has no memo.",
    "f.last_out_memo": "memo from the latest earlier TRANSFER or MFS_CASHOUT for the same account_id; missing if there is no such event or it has no memo.",
    "f.last_reset_method": "method from the latest earlier PASSWORD_RESET for the same customer.id; missing if there is no such event or it has no method.",
    "f.mins_since_device_change": "Whole minutes, rounded down, from this customer's latest earlier DEVICE_CHANGE to this event; missing if none.",
    "f.mins_since_fail": "Whole minutes, rounded down, from this customer's latest earlier LOGIN with success false to this event; missing if none.",
    "f.mins_since_login": "Whole minutes, rounded down, from this customer's latest earlier LOGIN with success true to this event; missing if none.",
    "f.mins_since_out": "Whole minutes, rounded down, from this account's latest earlier TRANSFER, MFS_CASHOUT, CARD_TXN or BILL_PAY to this event; missing if none.",
    "f.mins_since_reset": "Whole minutes, rounded down, from this customer's latest earlier PASSWORD_RESET to this event; missing if none.",
    "f.mins_since_sim_swap": "Whole minutes, rounded down, from this customer's latest earlier SIM_SWAP to this event; missing if none.",
    "f.new_device": "new_device_id from this customer's latest earlier DEVICE_CHANGE; missing if there is no such event or it has no new_device_id.",
    "f.out_cnt_60m": "Count of earlier TRANSFER, MFS_CASHOUT, CARD_TXN or BILL_PAY events for the same account_id in [t-60m,t]; the current event does not count; 0 if none.",
    "f.out_new_sum_90m": "Sum of amount on earlier TRANSFER events for the same account_id in [t-90m,t] with counterparty.first_seen missing or null; events without amount are skipped and the current event does not count; 0 if none.",
    "f.out_sum_30m_inc": "Sum of amount on earlier TRANSFER, MFS_CASHOUT, CARD_TXN or BILL_PAY events for the same account_id in [t-30m,t], also counting the current event if it qualifies; events without amount are skipped; 0 if none.",
    "f.payers_60m": "Distinct account_id values among earlier TRANSFER events to the same counterparty.account_id in [t-60m,t]; the current event does not count; 0 if none.",
    "f.senders_15m": "Distinct account_id values among earlier TRANSFER events to the same counterparty.account_id in [t-15m,t], also counting the current event if it qualifies; 0 if none.",
    "f.senders_to_cp_60m": "Distinct account_id values among earlier TRANSFER events to the same counterparty.account_id in [t-60m,t], also counting the current event if it qualifies; 0 if none.",
    "f.small_card_10m": "Count of earlier CARD_TXN events for the same card_id with amount <= 100 in [t-10m,t]; the current event does not count; 0 if none.",
    "f.tr_max_60m": "Largest amount among earlier TRANSFER events for the same account_id in [t-60m,t]; the current event does not count; missing if none.",
}

for _window in (20, 30, 45, 60):
    FEATURES[f"f.failed_logins_{_window}m"] = (
        f"Count of earlier LOGIN events for the same customer.id with success false in [t-{_window}m,t]; the current event does not count; 0 if none."
    )
for _window in (10, 15, 20, 25, 30):
    FEATURES[f"f.out_count_{_window}m"] = (
        f"Count of earlier TRANSFER, MFS_CASHOUT, CARD_TXN or BILL_PAY events for the same account_id in [t-{_window}m,t]; the current event does not count; 0 if none."
    )
for _window in (15, 30, 60, 90):
    FEATURES[f"f.out_sum_{_window}m"] = (
        f"Sum of amount on earlier TRANSFER, MFS_CASHOUT, CARD_TXN or BILL_PAY events for the same account_id in [t-{_window}m,t]; the current event does not count and events without amount are skipped; 0 if none."
    )

DECISIONS = {
    "APPROVE": "Approve the event.",
    "HOLD": "Hold the event for analysts.",
    "DECLINE": "Decline the event.",
}

REASONS = {
    "ACCOUNT_TAKEOVER": "Someone other than the customer has taken control of the account and is moving money out.",
    "MULE_ACTIVITY": "An account is being used to receive and pass on stolen money.",
    "SOCIAL_ENGINEERING_SCAM": "The real customer is sending money because a criminal tricked them.",
    "CARD_TESTING": "A stolen card is being tried with small charges before larger ones.",
    "DORMANT_REACTIVATION": "A long-inactive account is suddenly woken up and emptied by someone else.",
    "NONE": "Nothing to report.",
}

OUTCOME_FLAGS = {
    "freeze": "true when the rule says to freeze the account; otherwise false.",
    "stop": "true when the rule says not to check any further rules.",
    "continue": "the rule says to keep checking the rest, so stop is false.",
}

KEYWORDS = {
    **EVENT_FIELDS,
    **BUILTIN_FACTS,
    **FEATURES,
}
