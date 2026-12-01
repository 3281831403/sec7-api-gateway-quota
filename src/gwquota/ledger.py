"""API gateway quota policy, reservation lifecycle and usage reporting."""

from __future__ import annotations

import copy

STAGES = ("idle", "planned", "reserved", "settled", "reported")
_LEDGER_FIELDS = ("policy", "reservation", "report")


def parse_policy(raw):
    """Validate a quota policy document."""
    if not isinstance(raw, dict):
        return None
    plans = raw.get("plans")
    if not isinstance(plans, dict) or not plans:
        return None
    out = {}
    for name, spec in plans.items():
        if not isinstance(name, str) or not name or not isinstance(spec, dict):
            return None
        limit = spec.get("limit")
        window = spec.get("window")
        cost = spec.get("cost", 1)
        if not isinstance(limit, int) or isinstance(limit, bool) or limit <= 0:
            return None
        if not isinstance(window, int) or isinstance(window, bool) or window <= 0:
            return None
        if not isinstance(cost, int) or isinstance(cost, bool) or cost < 0:
            return None
        out[name] = {"limit": limit, "window": window, "cost": cost}
    default = raw.get("default_plan")
    if not isinstance(default, str) or default not in out:
        return None
    return {"plans": out, "default_plan": default}


def window_bucket(timestamp, window):
    """Return the fixed window bucket holding the timestamp."""
    if not isinstance(timestamp, int) or isinstance(timestamp, bool):
        return None
    if not isinstance(window, int) or isinstance(window, bool) or window <= 0:
        return None
    return timestamp // window


def _plan_for(policy, plan_name):
    if not isinstance(policy, dict):
        return None
    plans = policy.get("plans")
    if not isinstance(plans, dict):
        return None
    if plan_name is None:
        plan_name = policy.get("default_plan")
    plan = plans.get(plan_name)
    if not isinstance(plan, dict):
        return None
    return plan_name, plan


def new_ledger():
    """Create an empty quota ledger at the idle stage."""
    return {
        "stage": "idle",
        "policy": None,
        "reservation": None,
        "report": None,
        "windows": {},
        "reservations": {},
        "idempotency": {},
        "seq": 0,
        "audit": [],
        "checkpoint": {},
    }


def reserve(ledger, policy, plan_name=None, now=0, idem=None):
    """Reserve quota for one request, optionally under an idempotency key."""
    if not isinstance(ledger, dict) or not isinstance(ledger.get("windows"), dict):
        return None
    chosen = _plan_for(policy, plan_name)
    if chosen is None:
        return None
    name, plan = chosen
    bucket = window_bucket(now, plan["window"])
    if bucket is None:
        return None
    key = idem if isinstance(idem, str) else None
    idempotency = ledger.setdefault("idempotency", {})
    if key is not None and key in idempotency:
        existing = ledger.setdefault("reservations", {}).get(idempotency[key])
        if isinstance(existing, dict):
            return copy.deepcopy(existing)
        return None
    entry = ledger["windows"].setdefault(bucket, {"used": 0, "reserved": 0})
    available = plan["limit"] - entry["used"] - entry["reserved"]
    cost = plan["cost"]
    if cost > available:
        return None
    reservations = ledger.setdefault("reservations", {})
    ledger["seq"] = ledger.get("seq", 0) + 1
    reservation = {
        "id": "r" + str(ledger["seq"]),
        "plan": name,
        "bucket": bucket,
        "cost": cost,
        "state": "reserved",
        "idem": idem,
    }
    entry["reserved"] += cost
    reservations[reservation["id"]] = reservation
    if key is not None:
        idempotency[key] = reservation["id"]
    return copy.deepcopy(reservation)


def commit(ledger, reservation_id):
    """Commit a reservation, moving quota from reserved to used once."""
    if not isinstance(ledger, dict) or not isinstance(reservation_id, str):
        return None
    reservation = ledger.get("reservations", {}).get(reservation_id)
    if not isinstance(reservation, dict):
        return None
    if reservation.get("state") != "reserved":
        return None
    entry = ledger["windows"].get(reservation["bucket"])
    if not isinstance(entry, dict):
        return None
    entry["reserved"] -= reservation["cost"]
    entry["used"] += reservation["cost"]
    reservation["state"] = "committed"
    return copy.deepcopy(reservation)


def refund(ledger, reservation_id):
    """Release a still-reserved reservation; committed quota is untouched."""
    if not isinstance(ledger, dict) or not isinstance(reservation_id, str):
        return None
    reservation = ledger.get("reservations", {}).get(reservation_id)
    if not isinstance(reservation, dict):
        return None
    if reservation.get("state") != "reserved":
        return None
    entry = ledger["windows"].get(reservation["bucket"])
    if not isinstance(entry, dict):
        return None
    entry["reserved"] -= reservation["cost"]
    reservation["state"] = "refunded"
    return copy.deepcopy(reservation)


def usage(ledger, policy, plan_name=None, now=0):
    """Report used, reserved, limit and available quota for the window."""
    chosen = _plan_for(policy, plan_name)
    if chosen is None:
        return None
    name, plan = chosen
    bucket = window_bucket(now, plan["window"])
    if bucket is None:
        return None
    entry = ledger.get("windows", {}).get(bucket) or {"used": 0, "reserved": 0}
    available = plan["limit"] - entry["used"] - entry["reserved"]
    return {
        "plan": name,
        "bucket": bucket,
        "limit": plan["limit"],
        "used": entry["used"],
        "reserved": entry["reserved"],
        "available": available,
    }


def _snapshot(ledger):
    return {
        "stage": ledger["stage"],
        "policy": copy.deepcopy(ledger["policy"]),
        "reservation": copy.deepcopy(ledger["reservation"]),
        "report": copy.deepcopy(ledger["report"]),
    }


def advance(ledger, stage, payload=None):
    """Move exactly one stage forward along the quota pipeline."""
    if not isinstance(ledger, dict) or stage not in STAGES:
        return False
    current = STAGES.index(ledger.get("stage", "idle"))
    if STAGES.index(stage) != current + 1:
        ledger["audit"].append("out-of-order:" + stage)
        return False
    if stage == "planned":
        if not isinstance(payload, dict):
            return False
    elif stage == "reserved":
        if not isinstance(payload, dict) or "id" not in payload:
            return False
    elif stage == "settled":
        if not isinstance(payload, dict) or "state" not in payload:
            return False
    elif stage == "reported":
        if not isinstance(payload, dict):
            return False
    ledger["checkpoint"] = _snapshot(ledger)
    if stage == "planned":
        ledger["policy"] = copy.deepcopy(payload)
    elif stage == "reserved":
        ledger["reservation"] = copy.deepcopy(payload)
    elif stage == "settled":
        ledger["reservation"] = copy.deepcopy(payload)
    elif stage == "reported":
        ledger["report"] = copy.deepcopy(payload)
    ledger["stage"] = stage
    ledger["audit"].append("stage:" + stage)
    return True


def abort(ledger, reason="abort"):
    """Restore the checkpoint recorded before the last quota stage."""
    if not isinstance(ledger, dict):
        return None
    checkpoint = ledger.get("checkpoint")
    if isinstance(checkpoint, dict) and isinstance(checkpoint.get("stage"), str):
        ledger["stage"] = checkpoint["stage"]
        for field in _LEDGER_FIELDS:
            ledger[field] = copy.deepcopy(checkpoint.get(field))
    else:
        ledger["stage"] = "idle"
    ledger["audit"].append("abort:" + str(reason))
    return ledger