"""Public smoke tests for gateway quota accounting."""

from __future__ import annotations

from gwquota import (
    commit,
    new_ledger,
    parse_policy,
    reserve,
    usage,
    window_bucket,
)


def _policy(limit=10, window=60, cost=1):
    return parse_policy({"plans": {"free": {"limit": limit, "window": window, "cost": cost}}, "default_plan": "free"})


def test_public_zero_limit_is_rejected() -> None:
    assert _policy(limit=0) is None


def test_public_window_bucket_floors_the_timestamp() -> None:
    assert window_bucket(59, 60) == 0
    assert window_bucket(60, 60) == 1


def test_public_reservation_uses_the_plan_cost() -> None:
    ledger = new_ledger()
    reservation = reserve(ledger, _policy(cost=2), "free", 10)
    assert reservation is not None
    assert ledger["windows"][reservation["bucket"]]["reserved"] == 2


def test_public_commit_is_idempotent() -> None:
    ledger = new_ledger()
    policy = _policy(cost=3)
    reservation = reserve(ledger, policy, "free", 10)
    assert commit(ledger, reservation["id"]) is not None
    commit(ledger, reservation["id"])
    assert usage(ledger, policy, "free", 10)["used"] == 3


def test_public_usage_counts_reserved_quota() -> None:
    ledger = new_ledger()
    policy = _policy(limit=10, cost=1)
    reserve(ledger, policy, "free", 10)
    assert usage(ledger, policy, "free", 10)["available"] == 9