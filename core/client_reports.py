"""Scheduled client reports: a plain summary of the work done for a client, waiting for a person's approval before it is emailed.

Off unless CLIENT_REPORTS=true, and then only for a client an admin has switched on (with a recipient). On the chosen day and hour a
draft is built from FacykeOS's own records for that client alone (agent runs, saved outputs, workflow runs) and put in the Approvals queue
(core/approvals.py). NOTHING IS EMAILED until an admin or operator approves that exact text; approving sends it once, to the recipient
shown. A denied or unanswered draft is never sent.

Guarantees (each has a test):
  - No model call: the report is built from counts and titles, so it costs nothing, cannot invent anything and is the same every time.
  - One client only: every query is scoped to that client. Another client's work never appears.
  - No internal costs, no error texts, no agent prompts: counts of finished and unfinished work, deliverable titles and workflow names only.
  - Nothing to report means no draft (nobody is mailed an empty report).
  - What is approved is what is sent: the recipient, subject and text are stored and hashed by the approval gate and re-checked.
  - A period is drafted once automatically; a person may draft it again by hand unless one is already waiting or was sent.
  - A broken job never affects anything else: failures are logged and the next hour tries again.
"""
from __future__ import annotations

import html
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from core import approvals, tz
from core.auth import audit_log
from core.database import get_db
from core.utils import new_id, utcnow_str

logger = logging.getLogger("claudeos.client_reports")

SERVER = "@reports"                         # marks an approval as a client report ("@" cannot appear in an MCP server name)
TOOL = "send_client_report"
FREQUENCIES = ("weekly", "monthly")
_EMAIL_RE = re.compile(r"^[^\s@<>,;\"'()\\]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")
MAX_BODY = 12000
_OPEN = ("queued", "sent")                  # a period in one of these cannot be drafted again by hand


class ReportError(Exception):
    """A request that must not go ahead, with the HTTP status the API should answer."""
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _flag(raw: str) -> bool:
    return raw.strip().lower() in ("1", "true", "yes", "on")


def enabled() -> bool:
    return _flag(os.environ.get("CLIENT_REPORTS", "false"))


# ---- settings --------------------------------------------------------------------------------------------------------

def valid_email(value: str) -> bool:
    return bool(value) and len(value) <= 254 and bool(_EMAIL_RE.match(value))


def _defaults(namespace: str) -> dict:
    return {"namespace": namespace, "enabled": False, "frequency": "weekly", "send_day": 0, "hour": 8, "recipient": "", "updated_by": "", "updated_at": ""}


def get_settings(namespace: str) -> dict:
    with get_db() as conn:
        row = conn.execute("SELECT * FROM client_report_settings WHERE namespace = ?", (namespace,)).fetchone()
    if not row:
        return _defaults(namespace)
    d = dict(row)
    d["enabled"] = bool(d["enabled"])
    return d


def all_settings() -> list[dict]:
    """Every client, with its settings (defaults when none were saved)."""
    with get_db() as conn:
        slugs = [r["slug"] for r in conn.execute("SELECT slug FROM namespaces ORDER BY slug").fetchall()]
        saved = {r["namespace"]: dict(r) for r in conn.execute("SELECT * FROM client_report_settings").fetchall()}
    out = []
    for slug in slugs:
        d = saved.get(slug) or _defaults(slug)
        d["enabled"] = bool(d["enabled"])
        out.append(d)
    return out


def save_settings(namespace: str, body: dict, username: str) -> dict:
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM namespaces WHERE slug = ?", (namespace,)).fetchone():
            raise ReportError("Unknown client", 404)
    cur = get_settings(namespace)
    new = {
        "enabled": body.get("enabled", cur["enabled"]),
        "frequency": body.get("frequency", cur["frequency"]),
        "send_day": body.get("send_day", cur["send_day"]),
        "hour": body.get("hour", cur["hour"]),
        "recipient": body.get("recipient", cur["recipient"]),
    }
    if not isinstance(new["enabled"], bool):
        raise ReportError("`enabled` must be true or false")
    if new["frequency"] not in FREQUENCIES:
        raise ReportError("`frequency` must be weekly or monthly")
    day_lo, day_hi = (0, 6) if new["frequency"] == "weekly" else (1, 28)
    for key, lo, hi in (("send_day", day_lo, day_hi), ("hour", 0, 23)):
        v = new[key]
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            raise ReportError(f"`{key}` must be a whole number from {lo} to {hi}")
    new["recipient"] = str(new["recipient"] or "").strip()
    if new["recipient"] and not valid_email(new["recipient"]):
        raise ReportError("`recipient` is not a valid email address")
    if new["enabled"] and not new["recipient"]:
        raise ReportError("Give a recipient before switching reports on for this client")
    with get_db() as conn:
        conn.execute(
            "INSERT INTO client_report_settings (namespace, enabled, frequency, send_day, hour, recipient, updated_by, updated_at) VALUES (?,?,?,?,?,?,?,?) "
            "ON CONFLICT(namespace) DO UPDATE SET enabled=excluded.enabled, frequency=excluded.frequency, send_day=excluded.send_day, "
            "hour=excluded.hour, recipient=excluded.recipient, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
            (namespace, int(new["enabled"]), new["frequency"], new["send_day"], new["hour"], new["recipient"], username[:80], utcnow_str()))
    audit_log("client_report_settings", username=username, namespace=namespace,
              detail={"enabled": new["enabled"], "frequency": new["frequency"], "send_day": new["send_day"], "hour": new["hour"]})   # never the address
    return get_settings(namespace)


# ---- the period and the facts ----------------------------------------------------------------------------------------

def _utc(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def period_for(frequency: str, now: datetime | None = None) -> dict:
    """The last COMPLETE period in this computer's time zone: the seven days before today, or the previous calendar month."""
    local = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(tz.effective()))
    today = local.replace(hour=0, minute=0, second=0, microsecond=0)
    if frequency == "monthly":
        start_l, end_l = (today.replace(day=1) - timedelta(days=1)).replace(day=1), today.replace(day=1)
    else:
        start_l, end_l = today - timedelta(days=7), today
    last = end_l - timedelta(days=1)
    return {"start": _utc(start_l), "end": _utc(end_l), "label": f"{start_l:%d %B %Y} to {last:%d %B %Y}", "frequency": frequency}


def gather(namespace: str, start: str, end: str) -> dict:
    """Counts and titles for ONE client in [start, end). Nothing else is read."""
    win = (namespace, start, end)
    with get_db() as conn:
        agents = conn.execute(
            "SELECT COALESCE(NULLIF(a.display_name,''), a.name, 'Agent') AS agent, SUM(r.status='done') AS ok, SUM(r.status='failed') AS bad "
            "FROM agent_runs r LEFT JOIN agents a ON a.id = r.agent_id "
            "WHERE r.namespace = ? AND r.deleted_at IS NULL AND r.status IN ('done','failed') AND r.triggered_by <> 'eval' "
            "AND datetime(r.created_at) >= datetime(?) AND datetime(r.created_at) < datetime(?) GROUP BY 1 ORDER BY ok DESC, 1", win).fetchall()
        outputs = conn.execute(
            "SELECT title FROM outputs WHERE namespace = ? AND deleted_at IS NULL AND datetime(created_at) >= datetime(?) AND datetime(created_at) < datetime(?) "
            "ORDER BY created_at DESC LIMIT 10", win).fetchall()
        n_outputs = conn.execute(
            "SELECT COUNT(*) FROM outputs WHERE namespace = ? AND deleted_at IS NULL AND datetime(created_at) >= datetime(?) AND datetime(created_at) < datetime(?)", win).fetchone()[0]
        flows = conn.execute(
            "SELECT COALESCE(NULLIF(w.display_name,''), w.name) AS wf, SUM(wr.status IN ('done','completed','success')) AS ok, SUM(wr.status = 'failed') AS bad "
            "FROM workflow_runs wr JOIN workflows w ON w.id = wr.workflow_id "
            "WHERE w.namespace = ? AND wr.status IN ('done','completed','success','failed') "
            "AND datetime(wr.started_at) >= datetime(?) AND datetime(wr.started_at) < datetime(?) GROUP BY 1 ORDER BY ok DESC, 1", win).fetchall()
    return {
        "agents": [{"agent": r["agent"], "ok": r["ok"] or 0, "bad": r["bad"] or 0} for r in agents],
        "outputs": [r["title"] for r in outputs], "n_outputs": n_outputs,
        "workflows": [{"workflow": r["wf"], "ok": r["ok"] or 0, "bad": r["bad"] or 0} for r in flows],
    }


def _facts(namespace: str, per: dict) -> dict:
    """The report's facts, plus the estimated-time-saved lines when PROOF_OF_VALUE is on and set up for this client. The extra part can never break a report."""
    facts = gather(namespace, per["start"], per["end"])
    try:
        from core import proof_of_value
        facts["value"] = proof_of_value.section(namespace, per)
    except Exception:
        logger.exception("Proof of value: skipped for %s", namespace)
    return facts


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def render(display_name: str, label: str, facts: dict) -> tuple[str, str] | None:
    """(subject, plain-text body) from the facts, or None when there is nothing to report."""
    done = sum(a["ok"] for a in facts["agents"])
    flows_ok = sum(w["ok"] for w in facts["workflows"])
    if not (done or facts["n_outputs"] or flows_ok):
        return None
    unfinished = sum(a["bad"] for a in facts["agents"]) + sum(w["bad"] for w in facts["workflows"])
    lines = [f"Here is a summary of the work done for {display_name} from {label}.", ""]
    if done:
        lines.append(f"Work completed: {_plural(done, 'task', 'tasks')}")
        lines += [f"  - {a['agent']}: {a['ok']}" for a in facts["agents"] if a["ok"]]
        lines.append("")
    if facts["n_outputs"]:
        lines.append(f"Deliverables saved: {facts['n_outputs']}")
        lines += [f"  - {t}" for t in facts["outputs"]]
        if facts["n_outputs"] > len(facts["outputs"]):
            lines.append(f"  - and {facts['n_outputs'] - len(facts['outputs'])} more")
        lines.append("")
    if flows_ok:
        lines.append("Scheduled routines:")
        lines += [f"  - {w['workflow']}: ran {_plural(w['ok'], 'time', 'times')}" for w in facts["workflows"] if w["ok"]]
        lines.append("")
    if facts.get("value"):                       # proof of value (core/proof_of_value.py): only present when that switch is on and set up for this client
        lines += facts["value"] + [""]
    if unfinished:
        lines += [f"{_plural(unfinished, 'task', 'tasks')} did not finish and {'is' if unfinished == 1 else 'are'} being looked at.", ""]
    lines.append("If you have questions about any of this, please get in touch.")
    return f"Your work summary: {label}", "\n".join(lines)[:MAX_BODY]


def _html(body: str) -> str:
    safe = html.escape(body).replace("\n", "<br>").replace("  - ", "&nbsp;&nbsp;&bull; ")
    from core.notifications import _base_template
    return _base_template("Work summary", safe)


# ---- drafting --------------------------------------------------------------------------------------------------------

def _display(namespace: str) -> str:
    with get_db() as conn:
        row = conn.execute("SELECT display_name FROM namespaces WHERE slug = ?", (namespace,)).fetchone()
    return (row["display_name"] if row and row["display_name"] else namespace)


def preview(namespace: str) -> dict:
    """What the next report would say, without saving or queueing anything."""
    s = get_settings(namespace)
    per = period_for(s["frequency"])
    out = render(_display(namespace), per["label"], _facts(namespace, per))
    return {"namespace": namespace, "period": per["label"], "recipient": s["recipient"],
            "subject": out[0] if out else "", "body": out[1] if out else "", "nothing_to_report": out is None}


def _exists(namespace: str, start: str, end: str, statuses=None) -> bool:
    sql, args = "SELECT 1 FROM client_reports WHERE namespace=? AND period_start=? AND period_end=?", [namespace, start, end]
    if statuses:
        sql += " AND status IN (%s)" % ",".join("?" * len(statuses))
        args += list(statuses)
    with get_db() as conn:
        return conn.execute(sql, args).fetchone() is not None


def queue(namespace: str, created_by: str, automatic: bool = False) -> dict:
    """Draft the last complete period for this client and queue it for approval. Returns the stored report. Raises ReportError."""
    if not enabled():
        raise ReportError("Client reports are switched off (CLIENT_REPORTS)", 404)
    _sync()                                     # a draft denied or expired since anyone looked must not count as still waiting
    s = get_settings(namespace)
    if not s["recipient"] or not valid_email(s["recipient"]):
        raise ReportError("Set a valid recipient for this client first")
    per = period_for(s["frequency"])
    if automatic and _exists(namespace, per["start"], per["end"]):
        raise ReportError("Already handled for this period", 409)
    if _exists(namespace, per["start"], per["end"], _OPEN):
        raise ReportError("A report for this period is already waiting for approval or was sent", 409)
    out = render(_display(namespace), per["label"], _facts(namespace, per))
    rid = new_id()
    base = (rid, namespace, per["start"], per["end"], s["recipient"], created_by[:80])
    if out is None:
        _insert(base, "skipped", "", "", "Nothing to report for this period.", "")
        return get_report(rid)
    subject, body = out
    tool_input = {"report_id": rid, "to": s["recipient"], "subject": subject, "body": body}
    aid, message = approvals.request(namespace, "client-reports", rid, "client_report_send", SERVER, TOOL, tool_input)
    if aid is None:
        _insert(base, "skipped", subject, body, "Not queued: " + message[:200], "")
        return get_report(rid)
    _insert(base, "queued", subject, body, "", aid)
    audit_log("client_report_queued", username=created_by, namespace=namespace, detail={"report": rid, "approval": aid, "automatic": automatic})
    return get_report(rid)


def _insert(base, status, subject, body, note, approval_id) -> None:
    rid, namespace, start, end, recipient, created_by = base
    with get_db() as conn:
        conn.execute(
            "INSERT INTO client_reports (id, namespace, period_start, period_end, status, approval_id, recipient, subject, body, note, created_by, created_at, finished_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, namespace, start, end, status, approval_id, recipient, subject, body, note, created_by, utcnow_str(),
             utcnow_str() if status != "queued" else ""))


def scheduled_tick(now: datetime | None = None) -> int:
    """Called every hour. Drafts a report for each switched-on client whose day and hour have come. Never raises. Returns how many were queued."""
    if not enabled():
        return 0
    made = 0
    local = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(tz.effective()))
    try:
        with get_db() as conn:
            due = [dict(r) for r in conn.execute("SELECT * FROM client_report_settings WHERE enabled = 1").fetchall()]
    except Exception:
        logger.exception("Client reports: could not read the settings")
        return 0
    for s in due:
        try:
            day = local.weekday() if s["frequency"] == "weekly" else local.day
            if day != s["send_day"] or local.hour < s["hour"]:
                continue
            rep = queue(s["namespace"], "schedule", automatic=True)
            made += rep["status"] == "queued"
        except ReportError:
            continue                                  # already handled for this period, or not set up properly
        except Exception:
            logger.exception("Client reports: drafting for %s failed", s["namespace"])
    return made


# ---- reading ---------------------------------------------------------------------------------------------------------

def _sync() -> None:
    """A draft whose approval was denied or ran out of time is marked so; the approval gate stays the source of truth."""
    approvals.expire_due()
    with get_db() as conn:
        for status in ("denied", "expired"):
            conn.execute(
                "UPDATE client_reports SET status=?, finished_at=? WHERE status='queued' AND approval_id IN (SELECT id FROM action_approvals WHERE status=?)",
                (status, utcnow_str(), status))


def get_report(report_id: str) -> dict | None:
    _sync()
    with get_db() as conn:
        row = conn.execute("SELECT * FROM client_reports WHERE id = ?", (report_id,)).fetchone()
    return dict(row) if row else None


def list_reports(namespace: str | None = None, limit: int = 30) -> list[dict]:
    _sync()
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM client_reports WHERE (? IS NULL OR namespace = ?) ORDER BY created_at DESC LIMIT ?",
                            (namespace, namespace, max(1, min(int(limit), 200)))).fetchall()
    return [dict(r) for r in rows]


# ---- approval ---------------------------------------------------------------------------------------------------------

def run_action(tool: str, tool_input, namespace: str) -> tuple[bool, str]:
    """Called by the approval gate AFTER a person approved the exact stored text. Sends it once. Never raises; returns (ok, text for the approver)."""
    try:
        if not enabled():
            return False, "Client reports are switched off (CLIENT_REPORTS), so nothing was sent."
        if tool != TOOL:
            return False, "Refused: there is no such report action."
        if not isinstance(tool_input, dict) or set(tool_input) != {"report_id", "to", "subject", "body"} \
                or not all(isinstance(tool_input[k], str) for k in tool_input):
            return False, "Refused: the stored report is not what this action expects."
        to, subject, body = tool_input["to"].strip(), tool_input["subject"], tool_input["body"]
        if not valid_email(to) or "\n" in subject or "\r" in subject or not subject or len(subject) > 200 or not body or len(body) > MAX_BODY:
            return False, "Refused: the recipient, subject or text is not valid."
        with get_db() as conn:
            row = conn.execute("SELECT namespace, status FROM client_reports WHERE id = ?", (tool_input["report_id"],)).fetchone()
        if not row or row["namespace"] != namespace:
            return False, "Refused: that report does not belong to this client."
        if row["status"] != "queued":
            return False, f"This report is already {row['status']}; nothing was sent."
        from core import notifications
        if not notifications._is_configured():
            _finish(tool_input["report_id"], "failed", "Email is not set up (SMTP), so nothing was sent.")
            return False, "Email is not set up (SMTP_HOST, SMTP_USER, SMTP_PASSWORD), so nothing was sent."
        if not notifications.send_email(to, subject, _html(body)):
            _finish(tool_input["report_id"], "failed", "The mail server did not accept it.")
            return False, "The mail server did not accept the message. Nothing else was changed; draft it again from the Client Reports tab."
        _finish(tool_input["report_id"], "sent", "")
        audit_log("client_report_sent", namespace=namespace, detail={"report": tool_input["report_id"]})        # never the address or the text
        return True, f"Sent to {to}."
    except Exception as exc:
        logger.warning("Client report send failed: %s", exc)
        return False, "The report could not be sent and nothing else was changed."


def _finish(report_id: str, status: str, note: str) -> None:
    with get_db() as conn:
        conn.execute("UPDATE client_reports SET status=?, note=?, finished_at=? WHERE id=?", (status, note, utcnow_str(), report_id))
