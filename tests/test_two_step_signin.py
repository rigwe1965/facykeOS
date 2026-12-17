"""Two-step sign-in (TWO_STEP_SIGNIN): off changes nothing; on, the password alone gives no token."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from core import two_step
from core.auth import create_user, get_user_by_username, revoke_user_access
from core.database import get_db

LOGIN = {"username": "admin", "password": "Admin1234!"}


@pytest.fixture(autouse=True)
def _no_rate_limit(app, monkeypatch):
    from core.api.limiter import limiter
    monkeypatch.setattr(limiter, "enabled", False)
    monkeypatch.setenv("TWO_STEP_SIGNIN", "true")
    # A frozen clock for the codes, so a test cannot fail because a 30-second step ended in the middle of it.
    now = time.time()
    monkeypatch.setattr(two_step, "time", SimpleNamespace(time=lambda: now))


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def _login(client, **extra):
    return client.post("/api/v1/auth/login", json={**LOGIN, **extra})


def _code(secret, offset=0):
    return two_step.code_at(secret, int(two_step.time.time()) // two_step.PERIOD + offset)


def _turn_on(client, token):
    secret = client.post("/api/v1/auth/two-step/start", json={"password": LOGIN["password"]},
                         headers=_bearer(token)).json["secret"]
    done = client.post("/api/v1/auth/two-step/confirm", json={"code": _code(secret, -1)}, headers=_bearer(token))
    assert done.status_code == 200, done.json
    return secret, done.json


def test_rfc6238_vector():
    # RFC 6238 appendix B, SHA-1, T=59: 94287082 (the last 6 digits with 6-digit codes)
    assert two_step.code_at("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", 1) == "287082"


def test_password_alone_gives_no_token(client, admin_token):
    secret, _ = _turn_on(client, admin_token)
    r = _login(client)
    assert r.status_code == 401 and r.json["two_step_required"] is True
    assert "access_token" not in r.json and "refresh_token" not in r.json
    r = _login(client, code=_code(secret))
    assert r.status_code == 200 and r.json["access_token"]


def test_wrong_password_does_not_reveal_that_two_step_is_on(client, admin_token):
    _turn_on(client, admin_token)
    r = client.post("/api/v1/auth/login", json={"username": "admin", "password": "Wrong1234!x"})
    assert r.status_code == 401 and "two_step_required" not in r.json


def test_a_code_works_once(client, admin_token):
    secret, _ = _turn_on(client, admin_token)
    code = _code(secret)
    assert _login(client, code=code).status_code == 200
    assert _login(client, code=code).status_code == 401


def test_backup_code_works_once(client, admin_token):
    _, done = _turn_on(client, admin_token)
    assert len(done["backup_codes"]) == two_step.BACKUP_CODES
    backup = done["backup_codes"][0]
    assert _login(client, code=backup.upper()).status_code == 200
    assert _login(client, code=backup).status_code == 401


def test_wrong_codes_lock_the_account(client, admin_token):
    secret, _ = _turn_on(client, admin_token)
    for _ in range(5):
        assert _login(client, code="not-a-code").status_code == 401
    assert _login(client, code=_code(secret)).status_code == 423


def test_turning_it_on_ends_older_sessions(client, admin_token):
    before = _login(client).json
    _, done = _turn_on(client, admin_token)
    assert client.get("/api/v1/auth/me", headers=_bearer(admin_token)).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": before["refresh_token"]}).status_code == 401
    assert client.get("/api/v1/auth/me", headers=_bearer(done["access_token"])).status_code == 200


def test_secret_and_backup_codes_are_not_stored_in_the_clear(client, admin_token):
    secret, done = _turn_on(client, admin_token)
    with get_db() as conn:
        stored = conn.execute("SELECT secret FROM user_two_step").fetchone()["secret"]
        hashes = {r["code_hash"] for r in conn.execute("SELECT code_hash FROM user_backup_codes")}
    assert secret not in stored
    assert not hashes & set(done["backup_codes"])


def test_nothing_changes_at_sign_in_until_confirmed(client, admin_token):
    client.post("/api/v1/auth/two-step/start", json={"password": LOGIN["password"]}, headers=_bearer(admin_token))
    assert client.post("/api/v1/auth/two-step/confirm", json={"code": "abc"},
                       headers=_bearer(admin_token)).status_code == 400
    assert _login(client).status_code == 200


def test_setup_needs_the_password(client, admin_token):
    r = client.post("/api/v1/auth/two-step/start", json={"password": "nope"}, headers=_bearer(admin_token))
    assert r.status_code == 400 and "secret" not in r.json


def test_turning_it_off_needs_password_and_code(client, admin_token):
    secret, done = _turn_on(client, admin_token)
    headers = _bearer(done["access_token"])
    url = "/api/v1/auth/two-step/disable"
    assert client.post(url, json={"password": LOGIN["password"], "code": "000000x"}, headers=headers).status_code == 400
    assert client.post(url, json={"password": "nope", "code": _code(secret)}, headers=headers).status_code == 400
    assert client.post(url, json={"password": LOGIN["password"], "code": _code(secret)}, headers=headers).status_code == 200
    assert _login(client).status_code == 200


def test_switched_off_means_password_only(client, admin_token, monkeypatch):
    _turn_on(client, admin_token)
    monkeypatch.setenv("TWO_STEP_SIGNIN", "false")
    token = _login(client).json["access_token"]
    assert client.get("/api/v1/auth/two-step", headers=_bearer(token)).json["available"] is False
    assert client.post("/api/v1/auth/two-step/start", json={"password": LOGIN["password"]},
                       headers=_bearer(token)).status_code == 404


def test_only_admins_are_offered_it(client, admin_token):
    create_user("op", "Operator1234!", role="operator")
    token = client.post("/api/v1/auth/login", json={"username": "op", "password": "Operator1234!"}).json["access_token"]
    assert client.get("/api/v1/auth/two-step", headers=_bearer(token)).status_code == 403


def test_reset_script(client, admin_token):
    _turn_on(client, admin_token)
    from scripts.reset_two_step import main
    assert main(["admin"]) == 0
    assert not two_step.is_on(get_user_by_username("admin")["id"])
    assert _login(client).status_code == 200


# ── Things happening at the same moment ──────────────────────────────────────

def _admin_id():
    return get_user_by_username("admin")["id"]


def _live_refresh_sessions():
    with get_db() as conn:
        return conn.execute("SELECT COUNT(*) FROM user_sessions WHERE user_id = ? AND revoked = 0 "
                            "AND token_purpose = 'refresh'", (_admin_id(),)).fetchone()[0]


def test_a_password_sign_in_overtaken_by_turning_it_on_gets_nothing(client, admin_token, monkeypatch):
    from core.api.routes import auth_routes
    real = auth_routes.create_refresh_token

    def turned_on_meanwhile():
        # Runs after the sign-in has passed its checks and before its session is stored.
        monkeypatch.setattr(auth_routes, "create_refresh_token", real)
        assert two_step.confirm(_admin_id(), _code(two_step.start(_admin_id())), _generation())
        return real()

    monkeypatch.setattr(auth_routes, "create_refresh_token", turned_on_meanwhile)
    r = _login(client)
    assert r.status_code == 401 and "refresh_token" not in r.json
    assert two_step.is_on(_admin_id()) and _live_refresh_sessions() == 0


def test_a_secret_replaced_while_confirming_is_not_turned_on(client, admin_token, monkeypatch):
    first = two_step.start(_admin_id())
    real = two_step._matching_step

    def replaced_meanwhile(secret, code, after):
        step = real(secret, code, after)
        two_step.start(_admin_id())        # a second tab asks for a new secret
        return step

    monkeypatch.setattr(two_step, "_matching_step", replaced_meanwhile)
    with pytest.raises(two_step.Superseded):
        two_step.confirm(_admin_id(), _code(first), _generation())
    assert not two_step.is_on(_admin_id())


def test_it_is_not_turned_on_if_ending_the_sessions_fails(client, admin_token, monkeypatch):
    secret = two_step.start(_admin_id())

    def broken(conn, user_id):
        raise RuntimeError("stopped half way")

    monkeypatch.setattr(two_step, "revoke_user_access_in", broken)
    with pytest.raises(RuntimeError):
        two_step.confirm(_admin_id(), _code(secret), _generation())
    assert not two_step.is_on(_admin_id())


def test_wrong_codes_while_turning_it_on_lock_the_account(client, admin_token):
    client.post("/api/v1/auth/two-step/start", json={"password": LOGIN["password"]}, headers=_bearer(admin_token))
    statuses = [client.post("/api/v1/auth/two-step/confirm", json={"code": "abc"}, headers=_bearer(admin_token)).status_code
                for _ in range(6)]
    assert statuses[0] == 400 and statuses[-1] == 423


def test_a_late_turn_off_leaves_a_newer_set_up_alone(client, admin_token):
    _turn_on(client, admin_token)
    old = two_step.enrollment(_admin_id())
    two_step.disable(_admin_id())
    two_step.confirm(_admin_id(), _code(two_step.start(_admin_id())), _generation())
    assert two_step.disable(_admin_id(), only=old) is False
    assert two_step.is_on(_admin_id()) and two_step.backup_codes_left(_admin_id()) == 10


def _generation():
    return get_user_by_username("admin")["token_generation"]


def test_a_confirmation_overtaken_by_a_revocation_turns_nothing_on(client, admin_token):
    secret = two_step.start(_admin_id())
    before = _generation()
    revoke_user_access(_admin_id())      # a password change finishing while the confirmation was running
    with pytest.raises(two_step.Superseded):
        two_step.confirm(_admin_id(), _code(secret), before)
    assert not two_step.is_on(_admin_id())


def test_a_password_change_overtaken_by_a_revocation_changes_nothing(client, admin_token, monkeypatch):
    from core.api.routes import auth_routes
    real = auth_routes.hash_password

    def revoked_meanwhile(password):
        revoke_user_access(_admin_id())  # two-step sign-in being turned on
        return real(password)

    monkeypatch.setattr(auth_routes, "hash_password", revoked_meanwhile)
    r = client.post("/api/v1/auth/change-password", headers=_bearer(admin_token),
                    json={"current_password": LOGIN["password"], "new_password": "Different5678!x"})
    assert r.status_code == 401 and "refresh_token" not in r.json
    assert _login(client).status_code == 200     # the old password still works


def test_a_slow_code_check_does_not_touch_a_newer_set_up(client, admin_token, monkeypatch):
    _turn_on(client, admin_token)
    secret = two_step._unseal(two_step.enrollment(_admin_id()))
    real = two_step._matching_step

    def replaced_meanwhile(checked, code, after):
        step = real(checked, code, after)
        two_step.reset(_admin_id())
        with get_db() as conn:
            conn.execute("INSERT OR REPLACE INTO user_two_step(user_id, secret, last_step) VALUES (?, 'newer', 0)", (_admin_id(),))
        return step

    monkeypatch.setattr(two_step, "_matching_step", replaced_meanwhile)
    assert two_step.verify(_admin_id(), _code(secret)) is None
    with get_db() as conn:
        assert conn.execute("SELECT last_step FROM user_two_step WHERE user_id = ?", (_admin_id(),)).fetchone()[0] == 0


def test_a_confirmation_that_lost_a_race_is_not_counted_as_a_wrong_code(client, admin_token, monkeypatch):
    secret = client.post("/api/v1/auth/two-step/start", json={"password": LOGIN["password"]},
                         headers=_bearer(admin_token)).json["secret"]
    real = two_step._matching_step

    def replaced_meanwhile(checked, code, after):
        step = real(checked, code, after)
        two_step.start(_admin_id())
        return step

    monkeypatch.setattr(two_step, "_matching_step", replaced_meanwhile)
    r = client.post("/api/v1/auth/two-step/confirm", json={"code": _code(secret)}, headers=_bearer(admin_token))
    assert r.status_code == 409
    assert get_user_by_username("admin")["failed_attempts"] == 0


def test_a_turn_off_overtaken_by_a_revocation_removes_nothing(client, admin_token):
    _turn_on(client, admin_token)
    before = _generation()
    revoke_user_access(_admin_id())
    assert two_step.disable(_admin_id(), only=two_step.enrollment(_admin_id()), generation=before) is False
    assert two_step.is_on(_admin_id()) and two_step.backup_codes_left(_admin_id()) == 10
