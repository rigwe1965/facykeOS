"""Admin > Security: two-step sign-in for the signed-in admin's own account. Shows nothing unless TWO_STEP_SIGNIN=true."""
from __future__ import annotations

import requests
import streamlit as st


_SIGNED_OUT_CODES = "_two_step_codes_signed_out"


def render_codes_after_sign_out() -> bool:
    """Backup codes to save when turning it on also ended this session. True while they are on screen.

    The app calls this before anything that talks to the API: a 401 there clears the session, codes included."""
    codes = st.session_state.get(_SIGNED_OUT_CODES)
    if not codes:
        return False
    st.success("Two-step sign-in is on. Save these backup codes now: each works once, and they are not shown again.")
    st.code("\n".join(codes))
    st.info("Your session ended while it was being turned on, so you will need to sign in again.")
    if st.button("I have saved them", key="ts_saved_signed_out"):
        st.session_state.clear()
        st.rerun()
    return True


def render_two_step(api_base: str, auth_headers) -> None:
    def call(method: str, path: str = "", body: dict | None = None):
        try:
            r = requests.request(method, f"{api_base}/auth/two-step{path}", json=body, headers=auth_headers(), timeout=10)
            data = r.json()
        except (requests.RequestException, ValueError):
            return False, {"error": "Cannot reach the API server."}
        return r.ok, data

    ok, status = call("GET")
    if not ok or not status.get("available"):
        return

    st.divider()
    st.subheader("Two-step sign-in (your account)")

    codes = st.session_state.get("_two_step_codes")
    if codes:
        st.success("Two-step sign-in is on. Save these backup codes now: each works once, and they are not shown again.")
        st.code("\n".join(codes))
        if st.button("I have saved them", key="ts_saved"):
            st.session_state.pop("_two_step_codes", None)
            st.rerun()
        return

    if status.get("enabled"):
        st.write(f"**On.** Backup codes left: {status.get('backup_codes_left', 0)}.")
        password = st.text_input("Your password", type="password", key="ts_off_pw")
        code = st.text_input("Code from your app, or a backup code", key="ts_off_code")
        if st.button("Turn off two-step sign-in", key="ts_off"):
            ok, data = call("POST", "/disable", {"password": password, "code": code.strip()})
            if ok:
                st.rerun()
            st.error(data.get("error", "Could not turn it off."))
        return

    setup = st.session_state.get("_two_step_setup")
    if not setup:
        st.write("**Off.** Ask for a code from an authenticator app (Microsoft or Google Authenticator, 1Password) after your password.")
        password = st.text_input("Your password", type="password", key="ts_on_pw")
        if st.button("Set up two-step sign-in", key="ts_start"):
            ok, data = call("POST", "/start", {"password": password})
            if ok:
                st.session_state["_two_step_setup"] = data
                st.rerun()
            st.error(data.get("error", "Could not start."))
        return

    st.write("1. In your authenticator app, add an account with **Enter a setup key** (time based) and type this key:")
    st.code(setup["secret"])
    st.caption("Or paste this link into an app that accepts it:")
    st.code(setup["uri"])
    code = st.text_input("2. Type the 6-digit code the app now shows", key="ts_confirm_code")
    if st.button("Turn it on", type="primary", key="ts_confirm"):
        ok, data = call("POST", "/confirm", {"code": code.strip()})
        if ok:
            if data.get("sign_in_again"):
                st.session_state.clear()
                st.session_state[_SIGNED_OUT_CODES] = data["backup_codes"]
            else:
                _keep_signed_in(api_base, data)
                st.session_state["_two_step_codes"] = data["backup_codes"]
                st.session_state.pop("_two_step_setup", None)
            st.rerun()
        st.error(data.get("error", "Could not turn it on."))


def _keep_signed_in(api_base: str, data: dict) -> None:
    """Turning it on ends every session, this one included: use the new tokens and save a new page-reload session."""
    st.session_state["jwt_token"] = data["access_token"]
    st.session_state["refresh_token"] = data["refresh_token"]
    try:
        r = requests.post(f"{api_base}/auth/session", json={"refresh_token": data["refresh_token"]},
                          headers={"Authorization": f"Bearer {data['access_token']}"}, timeout=3)
        if r.ok:
            from dashboard.components.session_cookie import remember
            remember(r.json()["session_key"])
    except requests.RequestException:
        pass  # only means a page reload asks to sign in again
