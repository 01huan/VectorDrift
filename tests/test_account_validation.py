from types import SimpleNamespace

import pytest

from vector_drift.account.validation import (
    auth_error_kind,
    describe_auth_error,
    email_problem,
    normalize_email,
)


def test_normalize_email_folds_full_width_and_drops_invisible_characters():
    assert normalize_email("  Ｓａｍ＠Ｇｍａｉｌ．ｃｏｍ  ") == "Sam@Gmail.com"
    assert normalize_email("a\u200b@b.com") == "a@b.com"
    assert normalize_email("a@b.com\ufe0f") == "a@b.com"      # variation selector
    assert normalize_email("a@b.co\u3164m") == "a@b.com"      # Hangul filler
    assert normalize_email("a\x00@b.com") == "a@b.com"        # control character
    assert normalize_email(None) == ""
    assert normalize_email("  a@b.com ") == "a@b.com"


def test_email_problem_accepts_a_plausible_address():
    assert email_problem("samlin961112@gmail.com") is None
    assert email_problem("  a.b+tag@sub.example.co.uk ") is None
    # A quoted local part may legally contain spaces, dots and even an @.
    assert email_problem('"john doe"@example.com') is None
    assert email_problem('"a..b"@example.com') is None
    assert email_problem('"a@b"@example.com') is None
    assert email_problem('"a\\"b"@example.com') is None      # escaped quote


def test_email_problem_rejects_obvious_mistakes():
    assert email_problem("") is not None
    assert email_problem("not-an-email") is not None
    assert email_problem("a b@c.com") is not None
    assert email_problem("a@@b.com") is not None
    assert email_problem("a@b") is not None
    assert email_problem("a@.com") is not None
    assert email_problem("a@b.c") is not None
    assert email_problem("a@b..com") is not None
    assert email_problem(".a@b.com") is not None
    assert email_problem("a.@b.com") is not None
    assert email_problem("a@-b.com") is not None
    # Quotes excuse the local part, never the domain.
    assert email_problem('"a b"@exa mple.com') is not None
    assert email_problem('""@example.com') is not None


def test_auth_error_kind_reads_the_supabase_error():
    assert auth_error_kind(SimpleNamespace(
        code="invalid_credentials", message="Invalid login credentials")) == "invalid_credentials"
    assert auth_error_kind(Exception("Sign in failed: invalid credentials")) == "invalid_credentials"
    assert auth_error_kind(Exception("Email not confirmed")) == "email_unconfirmed"
    assert auth_error_kind(Exception("User already registered")) == "already_registered"
    assert auth_error_kind(Exception('Email address "x@y" is invalid')) == "invalid_email"
    assert auth_error_kind(Exception("email rate limit exceeded")) == "rate_limited"
    assert auth_error_kind(TimeoutError("timed out")) == "network"
    assert auth_error_kind(Exception("boom")) == "other"


def test_an_httpx_transport_error_is_a_network_error():
    httpx = pytest.importorskip("httpx")
    exc = httpx.RemoteProtocolError("Server disconnected without sending a response")
    assert auth_error_kind(exc) == "network"


def test_a_retryable_auth_error_is_a_network_error():
    errors = pytest.importorskip("supabase_auth.errors")
    exc = errors.AuthRetryableError("Request timeout", 504)
    assert auth_error_kind(exc) == "network"


def test_rate_limit_needs_the_words_not_any_substring():
    assert auth_error_kind(Exception("separate limit reached")) == "other"
    assert auth_error_kind(Exception("email rate limit exceeded")) == "rate_limited"
    # The SDK's own codes use underscores.
    assert auth_error_kind(Exception(
        "over_email_send_rate_limit For security purposes, you can only request this after 42 seconds."
    )) == "rate_limited"
    assert auth_error_kind(Exception("over_request_rate_limit")) == "rate_limited"


def test_a_bad_email_link_is_not_blamed_on_the_address():
    # The address itself may be fine: only the link expired.
    assert auth_error_kind(Exception("Email link is invalid or has expired")) == "other"


def test_describe_auth_error_keeps_unknown_text():
    assert describe_auth_error(Exception("invalid login credentials")) == \
        "Wrong email or password. Check the email address for typos."
    assert describe_auth_error(Exception("boom")) == "boom"
