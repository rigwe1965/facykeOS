"""Approval gates: a person decides before an agent's outside action runs.

Flow (see docs/CONNECTORS.md):
  1. An agent calls a connector tool whose access is "write". connectors.call_tool does NOT run it: it calls request() here
     and tells the agent the action is waiting for a person.
  2. An admin or operator opens the Approvals page (or POST /api/v1/approvals/<id>/approve) and sees exactly what would run.
  3. decide(approve=True) runs that stored input once, through the connector, and records the answer. decide(approve=False)
     records the refusal. Nothing else ever runs a write.

Guarantees (each has a test):
  * What runs is what was shown: the stored input is hashed when requested and re-checked before it runs; the approver
    must send the hash they saw.
  * Once: the pending -> executing step is one atomic UPDATE, so a double click or two people cannot run it twice.
  * Expires: an unanswered request stops being approvable after APPROVALS_TTL_H hours (default 24).
  * Bounded: at most APPROVALS_MAX_PENDING open requests per client (default 25), so a looping agent cannot flood the queue.
  * Audited: requested, approved, denied, executed and failed are written to the audit log.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from core.auth import audit_log
from core.database import get_db
from core.utils import new_id

logger = logging.getLogger("claudeos.approvals")

MAX_INPUT_CHARS = 20_000
MAX_RESULT_CHARS = 4_000
OPEN = ("pending", "executing")


class ApprovalError(Exception):
    """A decision could not be made. `status_code` is what the API answers; the message is safe to show a person."""

    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


def _bounded(raw: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(int(raw), high))
    except ValueError:
        return default


def ttl_hours() -> int:
    return _bounded(os.environ.get("APPROVALS_TTL_H", "24"), 24, 1, 24 * 14)


def max_pending() -> int:
    return _bounded(os.environ.get("APPROVALS_MAX_PENDING", "25"), 25, 1, 500)


def notify_enabled() -> bool:
    """Off unless APPROVALS_NOTIFY is true. Needs SMTP set up (see core/notifications.py); without it nothing is sent."""
    return os.environ.get("APPROVALS_NOTIFY", "false").strip().lower() in ("1", "true", "yes", "on")


def notify_recipient() -> str:
    return (os.environ.get("APPROVALS_NOTIFY_EMAIL", "").strip() or os.environ.get("NOTIFY_EMAIL", "").strip())


# At most one email per client in this window, so a looping agent cannot fill an inbox. The email says how many wait.
NOTIFY_COOLDOWN_S = 600
_last_notified: dict[str, float] = {}
_notify_lock = threading.Lock()


def _notify(namespace: str, agent_name: str, tool_name: str, approval_id: str, waiting: int, expires_at: str) -> None:
    """Best effort: never raises and never changes what happens to the request."""
    try:
        if not notify_enabled():
            return
        to = notify_recipient()
        if not to:
            logger.warning("APPROVALS_NOTIFY is on but neither APPROVALS_NOTIFY_EMAIL nor NOTIFY_EMAIL is set")
            return
        now = time.monotonic()
        with _notify_lock:
            if now - _last_notified.get(namespace, -NOTIFY_COOLDOWN_S) < NOTIFY_COOLDOWN_S:
                return
            _last_notified[namespace] = now
        from core import approval_links
        from core.notifications import notify_approval_waiting
        link = ""
        if approval_links.enabled():
            row = get(approval_id)
            if row:
                exp = datetime.strptime(expires_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
                link = approval_links.make_link(approval_id, row["input_hash"], int(exp))
        notify_approval_waiting(to, namespace, agent_name, tool_name, approval_id, waiting, expires_at, link)
    except Exception as exc:
        logger.warning("Approval notice failed: %s", exc)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical(tool_input) -> str:
    """One stable text form of the input, so the same input always has the same hash."""
    return json.dumps(tool_input if isinstance(tool_input, dict) else {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def input_hash(tool_input) -> str:
    return hashlib.sha256(canonical(tool_input).encode("utf-8")).hexdigest()


def expire_due() -> int:
    """Mark unanswered requests past their time as expired. Cheap; called before every list and decision."""
    with get_db() as conn:
        cur = conn.execute("UPDATE action_approvals SET status='expired' WHERE status='pending' AND expires_at <= ?", (_stamp(_now()),))
        return cur.rowcount or 0


def request(namespace: str, agent_name: str, run_id: str, tool_name: str, server: str, tool: str, tool_input,
            destination: str | None = None) -> tuple[str | None, str]:
    """Queue an action for a person. Returns (approval_id, message for the agent). id is None when it was refused."""
    text = canonical(tool_input)
    if len(text) > MAX_INPUT_CHARS:
        return None, "Tool error: the input is too large to queue for approval."
    expire_due()
    with get_db() as conn:
        open_count = conn.execute("SELECT COUNT(*) AS n FROM action_approvals WHERE namespace=? AND status IN ('pending','executing')",
                                  (namespace,)).fetchone()["n"]
        if open_count >= max_pending():
            return None, ("Tool error: too many actions are already waiting for approval for this client. "
                          "Do not retry; tell the user a person must review the pending actions first.")
        aid = new_id()
        expires_at = _stamp(_now() + timedelta(hours=ttl_hours()))
        conn.execute(
            "INSERT INTO action_approvals(id, namespace, agent_name, run_id, tool_name, server, tool, tool_input, input_hash, expires_at, "
            "destination) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (aid, namespace, (agent_name or "")[:100], (run_id or "")[:100], tool_name, server, tool, text, input_hash(tool_input),
             expires_at, destination))
    audit_log("approval_requested", namespace=namespace, detail={"approval": aid, "agent": agent_name, "tool": tool_name, "run": run_id})
    _notify(namespace, agent_name, tool_name, aid, open_count + 1, expires_at)
    return aid, (f"This action needs a person's approval and has NOT been run (request {aid[:8]}). "
                 "Tell the user it is waiting for approval. Do not try to do it another way.")


def _row(r) -> dict:
    d = dict(r)
    try:
        d["tool_input"] = json.loads(d["tool_input"])
    except ValueError:
        d["tool_input"] = {}
    return d


def list_approvals(status: str | None = None, namespace: str | None = None, limit: int = 100) -> list[dict]:
    expire_due()
    sql, args = "SELECT * FROM action_approvals WHERE 1=1", []
    if status:
        sql += " AND status = ?"
        args.append(status)
    if namespace:
        sql += " AND namespace = ?"
        args.append(namespace)
    sql += " ORDER BY requested_at DESC LIMIT ?"
    args.append(max(1, min(int(limit), 500)))
    with get_db() as conn:
        return [_row(r) for r in conn.execute(sql, args).fetchall()]


def get(approval_id: str) -> dict | None:
    expire_due()
    with get_db() as conn:
        r = conn.execute("SELECT * FROM action_approvals WHERE id = ?", (approval_id,)).fetchone()
    return _row(r) if r else None


def counts() -> dict:
    expire_due()
    with get_db() as conn:
        rows = conn.execute("SELECT status, COUNT(*) AS n FROM action_approvals GROUP BY status").fetchall()
    return {r["status"]: r["n"] for r in rows}


def decide(approval_id: str, approve: bool, username: str, user_id: str | None = None, note: str = "",
           seen_hash: str | None = None, ip: str = "") -> dict:
    """Approve (run it once) or deny. Raises ApprovalError with a message a person can read."""
    expire_due()
    existing = get(approval_id)
    if not existing:
        raise ApprovalError("Approval request not found", 404)
    if approve and seen_hash != existing["input_hash"]:
        raise ApprovalError("Send the input hash you reviewed (input_hash). It does not match this request.", 409)
    note = (note or "").strip()[:500]
    new_status = "executing" if approve else "denied"
    with get_db() as conn:     # the one atomic step: only a still-pending request can be decided, and only once
        cur = conn.execute(
            "UPDATE action_approvals SET status=?, decided_by=?, decided_at=?, decision_note=? WHERE id=? AND status='pending'",
            (new_status, username, _stamp(_now()), note, approval_id))
        if cur.rowcount != 1:
            raise ApprovalError("This request was already decided or has expired.", 409)
    detail = {"approval": approval_id, "tool": existing["tool_name"], "agent": existing["agent_name"]}
    if not approve:
        audit_log("approval_denied", user_id=user_id, username=username, ip=ip, namespace=existing["namespace"], detail=detail)
        return get(approval_id)
    audit_log("approval_approved", user_id=user_id, username=username, ip=ip, namespace=existing["namespace"], detail=detail)

    if input_hash(existing["tool_input"]) != existing["input_hash"]:     # the stored input was changed after it was shown
        return _finish(approval_id, "failed", "Refused: the stored input no longer matches its hash.", username, user_id, ip, existing)
    if existing["server"] == "@cortex":      # a Cortex proposal (cortex/proposals.py): a closed list of narrow, reversible actions
        from cortex import proposals
        ok, text = proposals.run_action(existing["tool"], existing["tool_input"], existing["namespace"])
        return _finish(approval_id, "executed" if ok else "failed", text, username, user_id, ip, existing)
    if existing["server"] == "@reports":     # a client report (core/client_reports.py): it emails the exact text that was shown, once
        from core import client_reports
        ok, text = client_reports.run_action(existing["tool"], existing["tool_input"], existing["namespace"])
        return _finish(approval_id, "executed" if ok else "failed", text, username, user_id, ip, existing)
    from core.tools import connectors
    # Requests stored before the column existed have no destination; run_approved refuses those for a remote server.
    pinned = {"requested_for": existing["destination"]} if existing.get("destination") else {}
    ok, text = connectors.run_approved(existing["tool_name"], existing["tool_input"], existing["namespace"], **pinned)
    return _finish(approval_id, "executed" if ok else "failed", text, username, user_id, ip, existing)


def _finish(approval_id, status, text, username, user_id, ip, existing) -> dict:
    with get_db() as conn:
        conn.execute("UPDATE action_approvals SET status=?, result_text=? WHERE id=?", (status, (text or "")[:MAX_RESULT_CHARS], approval_id))
    audit_log("approval_executed" if status == "executed" else "approval_failed", user_id=user_id, username=username, ip=ip,
              namespace=existing["namespace"], detail={"approval": approval_id, "tool": existing["tool_name"]})
    return get(approval_id)
