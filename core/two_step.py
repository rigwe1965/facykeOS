"""Two-step sign-in: a code from an authenticator app (TOTP, RFC 6238) after the password. Off unless TWO_STEP_SIGNIN=true.

An admin turns it on for their own account. The shared secret is stored encrypted with a key derived from
CLAUDEOS_SECRET_KEY, so a copy of the database alone does not give it away. Ten one-time backup codes cover a lost phone.
API keys are not sign-ins and are not affected. See docs/TWO_STEP_SIGNIN.md.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from typing import Optional
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

from core.auth import revoke_user_access_in
from core.database import get_db

PERIOD = 30
DIGITS = 6
BACKUP_CODES = 10


def enabled() -> bool:
    return os.environ.get("TWO_STEP_SIGNIN", "false").strip().lower() in ("1", "true", "yes", "on")


# ── Codes ─────────────────────────────────────────────────────────────────────

def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def code_at(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 15
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10 ** DIGITS).zfill(DIGITS)


def _matching_step(secret: str, code: str, after: int) -> Optional[int]:
    """The time step this code belongs to (one step of clock drift either way), or None. Steps up to `after` were used."""
    if len(code) != DIGITS or not (code.isascii() and code.isdigit()):
        return None
    now = int(time.time()) // PERIOD
    for step in (now, now - 1, now + 1):
        if step > after and hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def otpauth_uri(secret: str, username: str) -> str:
    return f"otpauth://totp/FacykeOS:{quote(username, safe='')}?secret={secret}&issuer=FacykeOS&digits={DIGITS}&period={PERIOD}"


# ── Storage ───────────────────────────────────────────────────────────────────

def _cipher() -> Fernet:
    from core.config import get_settings
    key = hashlib.sha256(b"two-step-signin:" + get_settings().CLAUDEOS_SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def _unseal(stored: Optional[str]) -> Optional[str]:
    """None when there is nothing, or when CLAUDEOS_SECRET_KEY changed since it was saved (backup codes still work then)."""
    if not stored:
        return None
    try:
        return _cipher().decrypt(stored.encode()).decode()
    except InvalidToken:
        return None


def _hash_backup(code: str) -> str:
    return hashlib.sha256(code.replace("-", "").lower().encode()).hexdigest()


def is_on(user_id: str) -> bool:
    with get_db() as conn:
        row = conn.execute("SELECT secret FROM user_two_step WHERE user_id = ?", (user_id,)).fetchone()
    return bool(row and row["secret"])


def backup_codes_left(user_id: str) -> int:
    with get_db() as conn:
        return conn.execute("SELECT COUNT(*) FROM user_backup_codes WHERE user_id = ?", (user_id,)).fetchone()[0]


def start(user_id: str) -> str:
    """Save a new secret as pending and return it. Nothing changes at sign-in until confirm() succeeds."""
    secret = new_secret()
    with get_db() as conn:
        conn.execute(
            "INSERT INTO user_two_step(user_id, pending_secret) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET pending_secret = excluded.pending_secret",
            (user_id, _cipher().encrypt(secret.encode()).decode()),
        )
    return secret


class Superseded(Exception):
    """The request was overtaken: its session was revoked, or the set-up changed, while it was running."""


def confirm(user_id: str, code: str, generation: int) -> Optional[tuple[list[str], int]]:
    """Turn two-step sign-in on if the code matches the pending secret, and end every session, in one transaction.

    `generation` is the token generation the caller was signed in with; if their access was revoked since, nothing happens.
    Returns (backup codes, shown once; the new token generation), or None if the code is wrong. Raises Superseded when
    the code was right but nothing may be turned on any more."""
    with get_db() as conn:
        row = conn.execute("SELECT pending_secret FROM user_two_step WHERE user_id = ?", (user_id,)).fetchone()
    pending = _unseal(row["pending_secret"]) if row else None
    step = _matching_step(pending, code.replace(" ", ""), 0) if pending else None
    if step is None:
        return None
    codes = [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}" for _ in range(BACKUP_CODES)]
    with get_db() as conn:
        # Only the secret whose code was just checked, and only once: a second tab may have replaced it meanwhile.
        turned_on = conn.execute(
            "UPDATE user_two_step SET secret = pending_secret, pending_secret = NULL, last_step = ?, "
            "enabled_at = CURRENT_TIMESTAMP WHERE user_id = ? AND pending_secret = ? AND secret IS NULL "
            "AND EXISTS (SELECT 1 FROM users WHERE id = ? AND token_generation = ?)",
            (step, user_id, row["pending_secret"], user_id, generation),
        )
        if not turned_on.rowcount:
            raise Superseded()
        conn.execute("DELETE FROM user_backup_codes WHERE user_id = ?", (user_id,))
        conn.executemany("INSERT INTO user_backup_codes(user_id, code_hash) VALUES (?, ?)",
                         [(user_id, _hash_backup(c)) for c in codes])
        new_generation = revoke_user_access_in(conn, user_id)
    return codes, new_generation


def verify(user_id: str, code: str) -> Optional[str]:
    """"app" or "backup" when the code is good (and now used up), else None."""
    code = code.replace(" ", "")
    with get_db() as conn:
        row = conn.execute("SELECT secret, last_step FROM user_two_step WHERE user_id = ?", (user_id,)).fetchone()
    if not row or not row["secret"]:
        return None
    secret = _unseal(row["secret"])
    step = _matching_step(secret, code, row["last_step"]) if secret else None
    with get_db() as conn:
        if step is not None:
            # The condition makes a code single-use even when two sign-ins arrive at the same moment.
            # "secret = ?" keeps a slow request from marking a time step used on a set-up made since it read the old one.
            used = conn.execute("UPDATE user_two_step SET last_step = ? WHERE user_id = ? AND secret = ? AND last_step < ?",
                                (step, user_id, row["secret"], step))
            return "app" if used.rowcount else None
        used = conn.execute("DELETE FROM user_backup_codes WHERE user_id = ? AND code_hash = ? "
                            "AND EXISTS (SELECT 1 FROM user_two_step WHERE user_id = ? AND secret = ?)",
                            (user_id, _hash_backup(code), user_id, row["secret"]))
        return "backup" if used.rowcount else None


def enrollment(user_id: str) -> Optional[str]:
    """Identifies the current set-up (its encrypted secret), or None when two-step sign-in is not on."""
    with get_db() as conn:
        row = conn.execute("SELECT secret FROM user_two_step WHERE user_id = ?", (user_id,)).fetchone()
    return row["secret"] if row else None


def disable(user_id: str, only: Optional[str] = None, generation: Optional[int] = None) -> bool:
    """Remove the set-up. With `only` (from enrollment()), a set-up made since then is left alone; with `generation`,
    nothing is removed if the caller's access was revoked since they were let in."""
    with get_db() as conn:
        removed = conn.execute(
            "DELETE FROM user_two_step WHERE user_id = ? AND (? IS NULL OR secret = ?) "
            "AND (? IS NULL OR EXISTS (SELECT 1 FROM users WHERE id = ? AND token_generation = ?))",
            (user_id, only, only, generation, user_id, generation))
        if (only is not None or generation is not None) and not removed.rowcount:
            return False
        conn.execute("DELETE FROM user_backup_codes WHERE user_id = ?", (user_id,))
    return True


def reset(user_id: str) -> None:
    """For the server script: remove the set-up and end every session in one transaction."""
    with get_db() as conn:
        conn.execute("DELETE FROM user_two_step WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM user_backup_codes WHERE user_id = ?", (user_id,))
        revoke_user_access_in(conn, user_id)
