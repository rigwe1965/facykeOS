"""Proof of value: an honest ESTIMATE of the time FacykeOS saved a client, for the client report.

Off unless PROOF_OF_VALUE=true, and then only for a client an admin has set assumptions for (minutes a person would have spent per finished
task and per finished routine run, and optionally an hourly rate). Pure arithmetic on the client's own finished-work counts: no model call,
no cost, nothing invented.

Guarantees (each has a test):
  - It is always called an estimate, and the assumptions it used are printed next to the number. It is never presented as measured.
  - Only finished work counts. Failed work, evals and other clients' work never count. Deliverables are not counted again (that would double count).
  - Money appears only when an hourly rate is set; the rate and currency are the agency's, shown as such.
  - No settings or the switch off means no section, so existing reports are unchanged.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone

from core import client_reports as cr
from core.auth import audit_log
from core.database import get_db
from core.utils import utcnow_str

_CUR = re.compile(r"^[A-Z]{3}$")
LIMITS = {"minutes_per_task": (0, 480), "minutes_per_routine": (0, 480), "hourly_rate": (0, 10000)}


def enabled() -> bool:
    return os.environ.get("PROOF_OF_VALUE", "false").strip().lower() in ("1", "true", "yes", "on")


def _defaults(namespace: str) -> dict:
    return {"namespace": namespace, "enabled": False, "minutes_per_task": 15, "minutes_per_routine": 10,
            "hourly_rate": 0, "currency": "EUR", "updated_by": "", "updated_at": ""}


def get_settings(namespace: str) -> dict:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM client_value_settings WHERE namespace = ?", (namespace,)).fetchone()
    if not row:
        return _defaults(namespace)
    d = dict(row)
    d["enabled"] = bool(d["enabled"])
    return d


def save_settings(namespace: str, body: dict, username: str) -> dict:
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM namespaces WHERE slug = ?", (namespace,)).fetchone():
            raise cr.ReportError("Unknown client", 404)
    new = {k: body.get(k, v) for k, v in get_settings(namespace).items() if k in ("enabled", "currency", *LIMITS)}
    if not isinstance(new["enabled"], bool):
        raise cr.ReportError("`enabled` must be true or false")
    for key, (lo, hi) in LIMITS.items():
        v = new[key]
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            raise cr.ReportError(f"`{key}` must be a whole number from {lo} to {hi}")
    new["currency"] = str(new["currency"] or "").strip().upper()
    if not _CUR.match(new["currency"]):
        raise cr.ReportError("`currency` must be three letters, for example EUR")
    if new["enabled"] and not (new["minutes_per_task"] or new["minutes_per_routine"]):
        raise cr.ReportError("Set minutes for at least one of tasks or routines before switching this on")
    with get_db() as conn:
        conn.execute(
            "INSERT INTO client_value_settings (namespace, enabled, minutes_per_task, minutes_per_routine, hourly_rate, currency, updated_by, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(namespace) DO UPDATE SET enabled=excluded.enabled, minutes_per_task=excluded.minutes_per_task, "
            "minutes_per_routine=excluded.minutes_per_routine, hourly_rate=excluded.hourly_rate, currency=excluded.currency, "
            "updated_by=excluded.updated_by, updated_at=excluded.updated_at",
            (namespace, int(new["enabled"]), new["minutes_per_task"], new["minutes_per_routine"], new["hourly_rate"], new["currency"],
             username[:80], utcnow_str()))
    audit_log("proof_of_value_settings", username=username, namespace=namespace, detail={k: new[k] for k in ("enabled", *LIMITS, "currency")})
    return get_settings(namespace)


def _counts(namespace: str, start: str, end: str) -> tuple[int, int]:
    """(finished agent tasks, finished routine runs) for one client in [start, end). Reuses the report's own query, so the two always agree."""
    facts = cr.gather(namespace, start, end)
    return sum(a["ok"] for a in facts["agents"]), sum(w["ok"] for w in facts["workflows"])


def _previous(period: dict) -> dict:
    """The complete period just before `period` (same length rules as the report)."""
    start = datetime.strptime(period["start"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    return cr.period_for(period["frequency"], start + timedelta(hours=1))


def _hours(tasks: int, routines: int, s: dict) -> float:
    return (tasks * s["minutes_per_task"] + routines * s["minutes_per_routine"]) / 60.0


def _fmt(hours: float) -> str:
    return f"{hours:.1f}".rstrip("0").rstrip(".") if hours != int(hours) else str(int(hours))


def compute(namespace: str, period: dict) -> dict | None:
    """The numbers for this client and period, or None when the feature is off, not set up, or there was no finished work."""
    if not enabled():
        return None
    s = get_settings(namespace)
    if not s["enabled"]:
        return None
    tasks, routines = _counts(namespace, period["start"], period["end"])
    if not (tasks or routines):
        return None
    prev = _previous(period)
    ptasks, proutines = _counts(namespace, prev["start"], prev["end"])
    hours, phours = _hours(tasks, routines, s), _hours(ptasks, proutines, s)
    return {"tasks": tasks, "routines": routines, "hours": round(hours, 2), "previous_hours": round(phours, 2),
            "value": round(hours * s["hourly_rate"]) if s["hourly_rate"] else 0, "settings": s}


def section(namespace: str, period: dict) -> list[str]:
    """Lines to add to a client report ([] when there is nothing honest to say)."""
    c = compute(namespace, period)
    if not c:
        return []
    s = c["settings"]
    parts = []
    if c["tasks"] and s["minutes_per_task"]:
        parts.append(f"{c['tasks']} finished {'task' if c['tasks'] == 1 else 'tasks'} x {s['minutes_per_task']} min")
    if c["routines"] and s["minutes_per_routine"]:
        parts.append(f"{c['routines']} routine {'run' if c['routines'] == 1 else 'runs'} x {s['minutes_per_routine']} min")
    if not parts:
        return []
    lines = [f"Estimated time saved: about {_fmt(c['hours'])} {'hour' if c['hours'] == 1 else 'hours'}",
             f"  - How this is worked out: {' + '.join(parts)}. This is an estimate based on the time a person would typically need, not a measurement."]
    if s["hourly_rate"]:
        lines.append(f"  - Estimated value at {s['hourly_rate']} {s['currency']} per hour: about {c['value']} {s['currency']}")
    if c["previous_hours"] > 0:
        diff = round(c["hours"] - c["previous_hours"], 2)
        way = "up" if diff > 0 else ("down" if diff < 0 else "unchanged")
        lines.append(f"  - Previous period: about {_fmt(c['previous_hours'])} hours" + ("" if way == "unchanged" else f" ({way} {_fmt(abs(diff))})"))
    return lines
