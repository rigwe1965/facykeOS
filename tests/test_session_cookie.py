"""Where the dashboard keeps its sign-in key between reloads (dashboard/components/session_cookie.py).

Off (the default): exactly as before, the key is in the address as ?_s=. On (DASHBOARD_SESSION_COOKIE=true): the key is
kept in a cookie and never put in the address; an old ?_s= address still works once and is then moved into the cookie."""
import secrets

import pytest
from streamlit.testing.v1 import AppTest

from dashboard.components import session_cookie as sc

KEY = secrets.token_urlsafe(32)


@pytest.mark.parametrize("value,expected", [(None, False), ("", False), ("false", False), ("no", False),
                                            ("true", True), ("1", True), ("ON", True), (" yes ", True)])
def test_enabled_only_when_switched_on(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("DASHBOARD_SESSION_COOKIE", raising=False)
    else:
        monkeypatch.setenv("DASHBOARD_SESSION_COOKIE", value)
    assert sc.enabled() is expected


def test_valid_key_accepts_only_url_safe_tokens():
    assert sc.valid_key(KEY)
    for bad in (None, "", "short", "a" * 129, 'abc"def;ghijklmnopq', "<script>alert(1)</script>", "a b c d e f g h i j", 123):
        assert not sc.valid_key(bad), bad


def test_set_script_has_the_safe_cookie_attributes():
    js = sc.cookie_script("set", KEY)
    assert f"{sc.COOKIE_NAME}={KEY}; Path=/; SameSite=Strict" in js
    assert "Max-Age" not in js and "Expires" not in js, "a browser-session cookie: gone when the browser closes"
    assert "'https:'?'; Secure':''" in js, "Secure whenever the page is on https"
    assert js.startswith("<script>") and js.count("<script>") == 1


def test_clear_script_expires_the_cookie():
    js = sc.cookie_script("clear")
    assert f"{sc.COOKIE_NAME}=; Path=/; Max-Age=0; SameSite=Strict" in js


def test_script_refuses_anything_but_a_key_or_a_known_operation():
    with pytest.raises(ValueError):
        sc.cookie_script("set", '"+alert(1)+"' + "x" * 20)
    with pytest.raises(ValueError):
        sc.cookie_script("delete")


# --- the flows, run inside Streamlit's own test runner ---

def _remember_app():
    import streamlit as st
    from dashboard.components import session_cookie as sc
    sc.remember(st.session_state["key"])
    st.session_state["pending"] = st.session_state.get(sc._PENDING)


def _forget_app():
    import streamlit as st
    from dashboard.components import session_cookie as sc
    sc.forget()
    st.session_state["pending"] = st.session_state.get(sc._PENDING)
    st.session_state["key_after"] = sc.read_key()[0]


def _read_app():
    import streamlit as st
    from dashboard.components import session_cookie as sc
    st.session_state["read"] = sc.read_key()


def _run(fn, key=KEY, query=None, state=None):
    at = AppTest.from_function(fn)
    at.session_state["key"] = key
    for k, v in (state or {}).items():
        at.session_state[k] = v
    for k, v in (query or {}).items():
        at.query_params[k] = v
    at.run()
    assert not at.exception, at.exception
    return at


def test_off_keeps_the_old_behaviour(monkeypatch):
    monkeypatch.delenv("DASHBOARD_SESSION_COOKIE", raising=False)
    at = _run(_remember_app)
    assert at.query_params[sc.URL_PARAM] in (KEY, [KEY]), "the key goes in the address, as before"
    assert at.session_state["pending"] is None, "no cookie is written"
    at = _run(_read_app, query={sc.URL_PARAM: KEY})
    assert at.session_state["read"] == (KEY, "url")
    at = _run(_forget_app, query={sc.URL_PARAM: KEY})
    assert sc.URL_PARAM not in at.query_params and at.session_state["pending"] is None


def test_on_never_puts_the_key_in_the_address(monkeypatch):
    monkeypatch.setenv("DASHBOARD_SESSION_COOKIE", "true")
    at = _run(_remember_app)
    assert sc.URL_PARAM not in at.query_params
    assert at.session_state["pending"] == ("set", KEY)


def test_on_an_old_address_is_still_read_and_sign_out_clears_both(monkeypatch):
    monkeypatch.setenv("DASHBOARD_SESSION_COOKIE", "true")
    at = _run(_read_app, query={sc.URL_PARAM: KEY})
    assert at.session_state["read"] == (KEY, "url"), "a bookmarked ?_s= address still restores once"
    at = _run(_forget_app, query={sc.URL_PARAM: KEY})
    assert sc.URL_PARAM not in at.query_params
    assert at.session_state["pending"] == ("clear", "")
    assert at.session_state["key_after"] is None, "after sign-out nothing is read back in the same visit"


def test_on_a_bad_key_is_never_queued_for_the_cookie(monkeypatch):
    monkeypatch.setenv("DASHBOARD_SESSION_COOKIE", "true")
    at = _run(_remember_app, key="<bad key>")
    assert at.session_state["pending"] is None
