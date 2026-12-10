"""Where the dashboard keeps its sign-in handle between page reloads.

Streamlit forgets st.session_state on every browser refresh, so after sign-in the dashboard asks the API for a session key
(POST /auth/session) and uses it to sign the person back in (GET /auth/session/<key>). By default that key sits in the
address as ?_s=<key>. Anyone who sees the address (a shared screen, a screenshot, a copied link, the browser history)
can then use the session until sign-out.

DASHBOARD_SESSION_COOKIE=true keeps the key in a cookie instead: never in the address. The cookie has no expiry date
(it ends when the browser closes), is limited to this site (SameSite=Strict) and is sent over https only when the page
is on https. It is written by a small script, so it cannot be HttpOnly; the server-side session (deleted on sign-out,
limited in time by the API) stays what decides whether a key still works.

Off by default: with the setting unset, nothing changes.
"""
import json
import os
import re

import streamlit as st

COOKIE_NAME = "fos_session"
URL_PARAM = "_s"
_PENDING = "_fos_session_cookie_op"
_SIGNED_OUT = "_fos_session_signed_out"
# secrets.token_urlsafe output; anything else is ignored rather than written into a script or a request path.
_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")


def enabled() -> bool:
    return os.environ.get("DASHBOARD_SESSION_COOKIE", "false").strip().lower() in ("1", "true", "yes", "on")


def valid_key(key) -> bool:
    return isinstance(key, str) and bool(_KEY_RE.match(key))


def cookie_script(op: str, key: str = "") -> str:
    """The browser script that sets (op="set") or removes (op="clear") the cookie on the dashboard page itself."""
    if op == "set":
        if not valid_key(key):
            raise ValueError("not a session key")
        value = f"{COOKIE_NAME}={key}; Path=/; SameSite=Strict"
    elif op == "clear":
        value = f"{COOKIE_NAME}=; Path=/; Max-Age=0; SameSite=Strict"
    else:
        raise ValueError(f"unknown cookie operation {op!r}")
    # json.dumps makes it a safe JavaScript string; the key itself is already limited to [A-Za-z0-9_-].
    return ("<script>(function(){var w=window.parent;"
            f"w.document.cookie={json.dumps(value)}+(w.location.protocol==='https:'?'; Secure':'');"
            "})();</script>")


def read_key():
    """The session key to restore from: the cookie when DASHBOARD_SESSION_COOKIE is on, then the address (old links)."""
    # After sign-out the browser may still send the old cookie until the page reloads: never sign back in with it.
    if enabled() and not st.session_state.get(_SIGNED_OUT):
        try:
            key = st.context.cookies.get(COOKIE_NAME)
        except Exception:
            key = None
        if valid_key(key):
            return key, "cookie"
    key = st.query_params.get(URL_PARAM)
    return (key, "url") if key else (None, None)


def remember(key: str) -> None:
    """After sign-in: keep the key in the cookie (setting on) or in the address (setting off, as before)."""
    if enabled():
        if valid_key(key):
            st.session_state[_PENDING] = ("set", key)
            st.session_state.pop(_SIGNED_OUT, None)
        drop_from_url()
    else:
        st.query_params[URL_PARAM] = key


def forget() -> None:
    """After sign-out or a key that no longer works: remove it from both places. Call after st.session_state.clear()."""
    drop_from_url()
    if enabled():
        st.session_state[_PENDING] = ("clear", "")
        st.session_state[_SIGNED_OUT] = True


def drop_from_url() -> None:
    try:
        if URL_PARAM in st.query_params:
            del st.query_params[URL_PARAM]
    except Exception:
        pass


def flush() -> None:
    """Write a pending cookie change in the browser. Call once per run, early, before any st.stop()."""
    op = st.session_state.pop(_PENDING, None)
    if not op:
        return
    import streamlit.components.v1 as components
    components.html(cookie_script(*op), height=0)
