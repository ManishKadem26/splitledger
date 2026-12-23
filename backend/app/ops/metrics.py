"""Business metrics. HTTP request metrics come from the instrumentator in app.main."""

from prometheus_client import Counter

MONEY_OPERATIONS = Counter(
    "splitledger_money_operations_total",
    "Money operations by type and outcome: success, replayed, or why it failed.",
    ["operation", "outcome"],
)
