"""Proof of value (core/proof_of_value.py): an honest ESTIMATE of time saved, added to the client report.

Pure arithmetic on one client's finished-work counts. These tests check that it is always labelled an estimate, that only finished work
of that client counts, that money appears only when a rate is set, and that off / not set up leaves every report exactly as before."""
import pytest

from core import client_reports as cr
from core import proof_of_value as pov
from core.database import get_db
from tests.test_client_reports import TO, _flow, _inside, _ns, _on, _out, _run, rp  # noqa: F401  (rp is the shared fixture)


@pytest.fixture()
def pv(rp, monkeypatch):  # noqa: F811
    monkeypatch.setenv("PROOF_OF_VALUE", "true")
    return rp


def _value_on(**kw):
    return pov.save_settings("acme", {"enabled": True, **kw}, "root")


def _body():
    return cr.preview("acme")["body"]


def test_off_by_default_and_without_settings_the_report_is_unchanged(rp, monkeypatch):
    _on(); _run(); _run()
    before = _body()
    monkeypatch.setenv("PROOF_OF_VALUE", "true")
    assert _body() == before                         # switch on, but no assumptions set for this client
    _value_on()
    monkeypatch.delenv("PROOF_OF_VALUE")
    assert _body() == before                         # assumptions saved, but the switch is off
    assert "Estimated time saved" not in before


def test_the_estimate_is_arithmetic_and_says_it_is_an_estimate(pv):
    _on(); _value_on(minutes_per_task=30, minutes_per_routine=10)
    for _ in range(4):
        _run()                                       # 4 x 30 = 120 min
    _flow(ok=3)                                      # 3 x 10 = 30 min  -> 150 min = 2.5 h
    body = _body()
    assert "Estimated time saved: about 2.5 hours" in body
    assert "4 finished tasks x 30 min" in body and "3 routine runs x 10 min" in body
    assert "estimate" in body and "not a measurement" in body
    assert "EUR" not in body                         # no rate set: hours only, no money


def test_money_appears_only_with_a_rate(pv):
    _on(); _run(); _run(); _run(); _run()            # 4 x 15 = 60 min = 1 h
    _value_on(hourly_rate=80, currency="eur")
    body = _body()
    assert "Estimated value at 80 EUR per hour: about 80 EUR" in body
    _value_on(hourly_rate=0)
    assert "EUR" not in _body()


def test_only_finished_work_of_this_client_counts(pv):
    _on(); _value_on(minutes_per_task=60)
    _run()                                           # counts
    _run(status="failed", error="boom")              # failed work does not count
    _run(triggered_by="eval")                        # evals do not count
    _run(deleted=True)                               # deleted does not count
    _run(ns="other")                                 # another client does not count
    _out()                                           # deliverables are not counted again
    body = _body()
    assert "Estimated time saved: about 1 hour" in body
    assert "1 finished task x 60 min" in body
    assert "boom" not in body


def test_comparison_with_the_previous_period(pv):
    _on(); _value_on(minutes_per_task=60)
    per = cr.period_for("weekly")
    prev = pov._previous(per)
    assert prev["end"] == per["start"]               # the period right before, no gap and no overlap
    inside_prev = _shift(prev["start"], 1)
    _run(when=inside_prev); _run(when=inside_prev)   # 2 h last-last week
    for _ in range(3):
        _run()                                       # 3 h last week
    assert "Previous period: about 2 hours (up 1)" in _body()


def _shift(stamp, hours):
    from datetime import datetime, timedelta
    return (datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S") + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")


def test_no_finished_work_means_no_section_and_no_report(pv):
    _on(); _value_on()
    _run(status="failed")
    assert cr.preview("acme")["nothing_to_report"] is True


def test_the_section_is_part_of_the_approved_text(pv):
    _on(); _value_on(minutes_per_task=20)
    _run(); _run(); _run()
    rep = cr.queue("acme", "root")
    assert rep["status"] == "queued" and "Estimated time saved: about 1 hour" in rep["body"]
    from core import approvals
    stored = approvals.get(rep["approval_id"])
    assert "Estimated time saved" in str(stored["tool_input"])       # what the person approves is what is sent


@pytest.mark.parametrize("body", [
    {"enabled": "yes"}, {"minutes_per_task": -1}, {"minutes_per_task": 481}, {"minutes_per_task": 1.5}, {"minutes_per_task": True},
    {"hourly_rate": -5}, {"hourly_rate": 10001}, {"currency": "EURO"}, {"currency": "1ab"}, {"currency": ""},
    {"enabled": True, "minutes_per_task": 0, "minutes_per_routine": 0},
])
def test_bad_settings_are_refused(pv, body):
    with pytest.raises(cr.ReportError):
        pov.save_settings("acme", body, "root")
    assert pov.get_settings("acme")["enabled"] is False


def test_unknown_client_and_the_audit_record(pv):
    with pytest.raises(cr.ReportError) as exc:
        pov.save_settings("ghost", {"enabled": True}, "root")
    assert exc.value.status == 404
    _value_on(hourly_rate=50)
    with get_db() as conn:
        assert conn.execute("SELECT 1 FROM auth_events WHERE event_type='proof_of_value_settings'").fetchone()


def test_a_failure_in_the_estimate_never_breaks_the_report(pv, monkeypatch):
    _on(); _value_on(); _run()
    monkeypatch.setattr(pov, "section", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    out = cr.preview("acme")
    assert out["nothing_to_report"] is False and "Estimated time saved" not in out["body"]


# ---- the API ---------------------------------------------------------------------------------------------------------

def _login(client, name, role, ns=None):
    from core.auth import create_user
    create_user(name, "Passw0rd!x", role=role, namespace=ns)
    r = client.post("/api/v1/auth/login", json={"username": name, "password": "Passw0rd!x"})
    return {"Authorization": f"Bearer {r.json['access_token']}"}


def test_api_off_answers_404(client, rp):
    admin = _login(client, "root", "admin")
    assert client.get("/api/v1/client-reports/acme/value", headers=admin).status_code == 404
    assert client.put("/api/v1/client-reports/acme/value", json={"enabled": True}, headers=admin).status_code == 404
    assert "value_enabled" in client.get("/api/v1/client-reports/settings", headers=admin).json
    assert client.get("/api/v1/client-reports/settings", headers=admin).json["value_enabled"] is False


def test_api_roles_and_round_trip(client, pv):
    admin, operator = _login(client, "root", "admin"), _login(client, "olga", "operator")
    cora, vic = _login(client, "cora", "client", "acme"), _login(client, "vic", "viewer", "acme")
    for who in (cora, vic):
        assert client.get("/api/v1/client-reports/acme/value", headers=who).status_code == 403
        assert client.put("/api/v1/client-reports/acme/value", json={"enabled": True}, headers=who).status_code == 403
    assert client.get("/api/v1/client-reports/acme/value", headers=operator).status_code == 200
    assert client.put("/api/v1/client-reports/acme/value", json={"enabled": True}, headers=operator).status_code == 403
    assert client.get("/api/v1/client-reports/acme/value").status_code == 401
    r = client.put("/api/v1/client-reports/acme/value", json={"enabled": True, "minutes_per_task": 20, "hourly_rate": 60, "currency": "usd"}, headers=admin)
    assert r.status_code == 200 and (r.json["minutes_per_task"], r.json["hourly_rate"], r.json["currency"]) == (20, 60, "USD")
    assert client.get("/api/v1/client-reports/acme/value", headers=admin).json["enabled"] is True
    assert client.put("/api/v1/client-reports/acme/value", json={"hourly_rate": -1}, headers=admin).status_code == 400
    assert client.put("/api/v1/client-reports/ghost/value", json={"enabled": True}, headers=admin).status_code == 404
    assert client.put("/api/v1/client-reports/acme/value", data="nope", headers=admin).status_code == 400
