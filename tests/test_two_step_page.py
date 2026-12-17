"""The sign-in form asks for the code only after the API says it is needed, and keeps the password."""
from streamlit.testing.v1 import AppTest


class _Response:
    def __init__(self, status, body):
        self.status_code, self._body, self.ok = status, body, status < 400

    def json(self):
        return self._body


def _page():
    from dashboard.components.login_form import render_login
    render_login()


def test_code_field_appears_and_is_sent(monkeypatch):
    sent = []

    def post(url, json=None, **kwargs):
        sent.append(json)
        return _Response(401, {"two_step_required": True})

    monkeypatch.setattr("requests.post", post)
    at = AppTest.from_function(_page, default_timeout=30).run()
    assert not [t for t in at.text_input if t.key == "li_code"]
    at.text_input(key="li_username").input("admin")
    at.text_input(key="li_password").input("Admin1234!")
    at.button[0].click().run()
    assert at.text_input(key="li_password").value == "Admin1234!"
    assert "code" not in sent[0]
    at.text_input(key="li_code").input("123456")
    at.button[0].click().run()
    assert sent[1] == {"username": "admin", "password": "Admin1234!", "code": "123456"}
    assert [e.value for e in at.error] == ["That code is not valid."]


def _codes_page():
    import streamlit as st

    from dashboard.components.two_step import render_codes_after_sign_out

    if render_codes_after_sign_out():
        st.stop()
    st.write("past the codes")


def test_backup_codes_stay_on_screen_until_saved():
    at = AppTest.from_function(_codes_page, default_timeout=30)
    at.session_state["_two_step_codes_signed_out"] = ["aaaaaa-bbbbbb", "cccccc-dddddd"]
    at.run()
    assert at.code[0].value == "aaaaaa-bbbbbb\ncccccc-dddddd"
    assert at.run().code, "they survive another rerun"
    at.button(key="ts_saved_signed_out").click().run()
    assert "_two_step_codes_signed_out" not in at.session_state
