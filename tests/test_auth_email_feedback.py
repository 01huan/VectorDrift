"""The auth screens' feedback: clean email, and never promise a sent email.

Tests run with an English language preference (see conftest), so the status
strings asserted here are the untranslated templates.
"""

from types import SimpleNamespace

import pytest

from vector_drift.scenes.auth import LoginScene, RegisterScene
from vector_drift.scenes.base import SceneManager

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager(account):
    audio = SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                            start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)
    return SceneManager(audio, account_manager=account)


def _account(**overrides):
    base = dict(
        is_configured=lambda: True,
        is_busy=False,
        sign_in_async=lambda email, password, on_success=None, on_error=None: None,
        sign_up_async=lambda email, password, name=None, on_success=None, on_error=None: None,
        request_password_reset_async=lambda email, on_success=None, on_error=None: None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_login_sends_the_normalized_email():
    sent = []
    account = _account(
        sign_in_async=lambda email, password, on_success=None, on_error=None:
            sent.append((email, password)))
    scene = LoginScene(_manager(account))
    scene.email_input.text = "  Ｓａｍ＠Ｇｍａｉｌ．ｃｏｍ "
    scene.password_input.text = "pw"
    scene._try_login()
    assert sent == [("Sam@Gmail.com", "pw")]
    assert scene.email_input.text == "Sam@Gmail.com"


def test_login_does_not_send_an_obviously_invalid_email():
    sent = []
    account = _account(sign_in_async=lambda *a, **k: sent.append(a))
    scene = LoginScene(_manager(account))
    scene.email_input.text = "not-an-email"
    scene.password_input.text = "pw"
    scene._try_login()
    assert sent == []
    assert scene.status == "Enter a valid email address."


def test_login_explains_wrong_credentials():
    errors = []
    account = _account(
        sign_in_async=lambda email, password, on_success=None, on_error=None:
            errors.append(on_error))
    scene = LoginScene(_manager(account))
    scene.email_input.text = "a@b.com"
    scene.password_input.text = "pw"
    scene._try_login()
    errors[0](Exception("Invalid login credentials"))
    assert scene.status == "Wrong email or password. Check the email address for typos."


def test_reset_never_claims_an_email_was_sent():
    callbacks = []
    account = _account(
        request_password_reset_async=lambda email, on_success=None, on_error=None:
            callbacks.append((email, on_success)))
    scene = LoginScene(_manager(account))
    scene.email_input.text = "samlin961112@gmail.com.tw"
    scene._forgot_password()
    email, ok = callbacks[0]
    assert email == "samlin961112@gmail.com.tw"
    ok()
    # Supabase answers 200 even for an address with no account: the message
    # must stay conditional and echo the address so a typo can be spotted.
    assert email in scene.status
    assert scene.status.startswith("If ")
    assert "sent." in scene.status


def test_reset_rejects_an_obviously_invalid_email():
    calls = []
    account = _account(
        request_password_reset_async=lambda email, on_success=None, on_error=None:
            calls.append(email))
    scene = LoginScene(_manager(account))
    scene.email_input.text = "a@b"
    scene._forgot_password()
    assert calls == []
    assert scene.status == "Enter a valid email address."


def test_register_points_an_existing_account_to_login():
    errors = []
    account = _account(
        sign_up_async=lambda email, password, name=None, on_success=None, on_error=None:
            errors.append(on_error))
    scene = RegisterScene(_manager(account))
    scene.email_input.text = "a@b.com"
    scene.password_input.text = "123456"
    scene.confirm_input.text = "123456"
    scene._try_register()
    errors[0](Exception("User already registered"))
    assert scene.status == "This email is already registered. Use Login or Forgot password."


def test_register_reports_an_invalid_email():
    errors = []
    account = _account(
        sign_up_async=lambda email, password, name=None, on_success=None, on_error=None:
            errors.append(on_error))
    scene = RegisterScene(_manager(account))
    scene.email_input.text = "a@b.com"
    scene.password_input.text = "123456"
    scene.confirm_input.text = "123456"
    scene._try_register()
    errors[0](Exception('Email address "a@b.com" is invalid'))
    assert scene.status == "This email address is not valid. Check it for typos."
