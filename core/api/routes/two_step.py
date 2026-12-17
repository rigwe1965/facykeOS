"""Two-step sign-in routes, for an admin's own account. Signed-in people only, never an API key. Off unless TWO_STEP_SIGNIN=true.

  GET  /api/v1/auth/two-step          {"available", "enabled", "backup_codes_left"}  (answers while off, so the page can hide itself)
  POST /api/v1/auth/two-step/start    {"password"}          -> {"secret", "uri"}
  POST /api/v1/auth/two-step/confirm  {"code"}              -> {"backup_codes", "access_token", "refresh_token"}; ends all other sessions
  POST /api/v1/auth/two-step/disable  {"password", "code"}
"""
from flask import Blueprint, g, jsonify, request

from core import two_step
from core.api.limiter import limiter
from core.auth import (
    audit_log, check_lockout, clear_failed_attempts, create_access_token, create_refresh_token, get_user_by_id,
    record_failed_attempt, require_auth, require_role, store_refresh_token, verify_password,
)

two_step_bp = Blueprint("two_step", __name__, url_prefix="/api/v1/auth/two-step")


def _refuse():
    if not two_step.enabled():
        return jsonify({"error": "Two-step sign-in is switched off (TWO_STEP_SIGNIN)"}), 404
    if g.auth_method != "jwt":
        return jsonify({"error": "Sign in with your account to change this"}), 403
    return None


def _password_checked_user(body):
    """(user, None) when the password is right, else (None, error response). Wrong passwords count towards the lockout."""
    user = get_user_by_id(g.user_id)
    if check_lockout(user) is not None:
        return None, (jsonify({"error": "Account locked"}), 423)
    if not verify_password(str(body.get("password") or ""), user["password_hash"]):
        record_failed_attempt(user["id"])
        return None, (jsonify({"error": "Password incorrect"}), 400)
    return user, None


def _audit(event):
    audit_log(event, user_id=g.user_id, username=g.username, ip=request.remote_addr or "",
              ua=request.headers.get("User-Agent", ""))


@two_step_bp.get("")
@require_auth
@require_role("admin")
def status():
    available = two_step.enabled() and g.auth_method == "jwt"
    on = available and two_step.is_on(g.user_id)
    return jsonify({"available": available, "enabled": on,
                    "backup_codes_left": two_step.backup_codes_left(g.user_id) if on else 0})


@two_step_bp.post("/start")
@limiter.limit("5 per minute")
@require_auth
@require_role("admin")
def start():
    refused = _refuse()
    if refused:
        return refused
    user, error = _password_checked_user(request.get_json(silent=True) or {})
    if error:
        return error
    if two_step.is_on(user["id"]):
        return jsonify({"error": "Already on. Turn it off first to set up a new phone."}), 409
    secret = two_step.start(user["id"])
    return jsonify({"secret": secret, "uri": two_step.otpauth_uri(secret, user["username"])})


@two_step_bp.post("/confirm")
@limiter.limit("10 per minute")
@require_auth
@require_role("admin")
def confirm():
    refused = _refuse()
    if refused:
        return refused
    body = request.get_json(silent=True) or {}
    if two_step.is_on(g.user_id):
        return jsonify({"error": "Already on"}), 409
    user = get_user_by_id(g.user_id)
    if check_lockout(user) is not None:
        return jsonify({"error": "Account locked"}), 423
    try:
        confirmed = two_step.confirm(user["id"], str(body.get("code") or ""), g.token_generation)
    except two_step.Superseded:
        # Not a wrong code, so it does not count towards the lockout.
        return jsonify({"error": "Your session or set-up changed meanwhile. Sign in again, then start over."}), 409
    if confirmed is None:
        record_failed_attempt(user["id"])
        return jsonify({"error": "That code does not match. Check the clock on your phone and try the next code."}), 400
    # confirm() ended every session, those opened with the password alone included; hand this caller a fresh pair.
    codes, generation = confirmed
    clear_failed_attempts(user["id"])
    _audit("two_step_enabled")
    access = create_access_token(user["id"], user["username"], user["role"], user.get("namespace"),
                                 token_generation=generation)
    raw_refresh, refresh_hash = create_refresh_token()
    if not store_refresh_token(user["id"], refresh_hash, ip=request.remote_addr or "",
                               ua=request.headers.get("User-Agent", ""), token_generation=generation):
        # Access was revoked again just now: it is on, so still hand over the backup codes, but no session.
        return jsonify({"backup_codes": codes, "sign_in_again": True})
    return jsonify({"backup_codes": codes, "access_token": access, "refresh_token": raw_refresh})


@two_step_bp.post("/disable")
@limiter.limit("5 per minute")
@require_auth
@require_role("admin")
def disable():
    refused = _refuse()
    if refused:
        return refused
    body = request.get_json(silent=True) or {}
    user, error = _password_checked_user(body)
    if error:
        return error
    enrolled = two_step.enrollment(user["id"])
    if not two_step.verify(user["id"], str(body.get("code") or "")):
        record_failed_attempt(user["id"])
        return jsonify({"error": "That code is not valid"}), 400
    if not enrolled or not two_step.disable(user["id"], only=enrolled, generation=g.token_generation):
        return jsonify({"error": "Two-step sign-in was changed meanwhile. Reload the page."}), 409
    _audit("two_step_disabled")
    return jsonify({"enabled": False})
