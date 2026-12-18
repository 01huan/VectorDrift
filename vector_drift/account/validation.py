"""Email cleanup and readable messages for the account screens.

Supabase reports failures as terse English error codes ("Invalid login
credentials", "email_address_invalid", ...).  The screens turn them into
sentences a player can act on, and the address is cleaned before it is sent:
a full-width character from a CJK IME or a zero-width space from a copied
address looks identical on screen but makes the server reject it.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional, Tuple


# Characters that render as nothing but are not category Cf: the braille
# blank, Hangul fillers (U+3164 becomes U+1160 under NFKC), and the variation
# selectors (handled by range in _visible).
_INVISIBLE = frozenset("\u2800\u115f\u1160\u3164\uffa0")


def _visible(ch: str) -> bool:
    code = ord(ch)
    return (
        unicodedata.category(ch) not in ("Cf", "Cc")
        and ch not in _INVISIBLE
        and not 0xFE00 <= code <= 0xFE0F        # variation selectors
        and not 0xE0100 <= code <= 0xE01EF      # variation selectors supplement
    )


def normalize_email(value: object) -> str:
    """The address as it should be sent: trimmed, no invisible characters.

    NFKC folds full-width forms (＠, ．, full-width letters) to ASCII, and
    characters that render as nothing (zero-width space/joiners, BOM,
    fillers, variation selectors) are dropped.
    """
    text = unicodedata.normalize("NFKC", "" if value is None else str(value))
    return "".join(ch for ch in text if _visible(ch)).strip()


def _split_email(text: str) -> Tuple[Optional[str], Optional[str]]:
    """Split at the @ outside quotes: (local, domain), or (None, None)."""
    in_quotes = False
    escaped = False
    for index, ch in enumerate(text):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_quotes:
            escaped = True
        elif ch == '"':
            in_quotes = not in_quotes
        elif ch == "@" and not in_quotes:
            return text[:index], text[index + 1:]
    return None, None


def email_problem(value: object) -> Optional[str]:
    """Why the address cannot be right, or None when it is plausible.

    The server stays the authority (it also checks the domain); this only
    catches obvious mistakes before a round trip.  A quoted local part
    ("john doe"@example.com) may contain spaces, dots and even an @.
    """
    text = normalize_email(value)
    if not text:
        return "missing email"
    local, domain = _split_email(text)
    if not local or not domain:
        return "one @ with text on both sides is required"
    if "@" in domain:
        return "more than one @"
    quoted = local.startswith('"') and local.endswith('"')
    if quoted and not local[1:-1]:
        return "the local part is empty"
    if any(ch.isspace() for ch in domain):
        return "spaces in the domain"
    if any(ch.isspace() for ch in local) and not quoted:
        return "spaces in email"
    if not quoted and (local.startswith(".") or local.endswith(".")):
        return "the local part cannot start or end with a dot"
    if ".." in domain or (not quoted and ".." in local):
        return "two dots in a row"
    if "." not in domain or domain.startswith(".") or domain.endswith("."):
        return "the domain needs a dot"
    labels = domain.split(".")
    if any(not label for label in labels):
        return "empty domain part"
    if any(label.startswith("-") or label.endswith("-") for label in labels):
        return "a domain part cannot start or end with a dash"
    if len(labels[-1]) < 2:
        return "the domain ending is too short"
    return None


def auth_error_kind(exc: BaseException) -> str:
    """Classify a Supabase auth error into the advice a screen can show.

    One of "invalid_credentials", "email_unconfirmed", "already_registered",
    "invalid_email", "rate_limited", "network" or "other".
    """
    parts = []
    for attr in ("code", "error_code", "message", "msg"):
        value = getattr(exc, attr, None)
        if value:
            parts.append(str(value))
    parts.append(str(exc))
    text = " ".join(parts).lower()
    if ("invalid_credentials" in text or "invalid login credentials" in text
            or "invalid credentials" in text):
        return "invalid_credentials"
    if "email_not_confirmed" in text or "email not confirmed" in text:
        return "email_unconfirmed"
    if "user_already_exists" in text or "already registered" in text:
        return "already_registered"
    # Only an address complaint, not "Email link is invalid or has expired":
    # telling the player their address is invalid for a bad link would mislead.
    if "email_address_invalid" in text or ("email address" in text and "invalid" in text):
        return "invalid_email"
    # Not \b: the SDK's codes are over_email_send_rate_limit and
    # over_request_rate_limit, where "_" is a word character.  The lookbehind
    # still keeps "separate limit" from matching.
    if re.search(r"(?<![a-z])rate[ _-]?limit", text):
        return "rate_limited"
    if isinstance(exc, (ConnectionError, TimeoutError, OSError)):
        return "network"
    try:
        import httpx

        if isinstance(exc, httpx.TransportError):
            return "network"
    except Exception:  # noqa: BLE001 - httpx comes with the optional Supabase SDK
        pass
    try:
        from supabase_auth.errors import AuthRetryableError

        if isinstance(exc, AuthRetryableError):
            return "network"
    except Exception:  # noqa: BLE001 - the SDK is optional
        pass
    if "timed out" in text or "connection" in text or "network" in text:
        return "network"
    return "other"


# Full sentences, ready to be passed to i18n.t(): the catalogs translate them,
# so a known cause is shown in the player's language instead of English code.
_DESCRIPTIONS = {
    "invalid_credentials": "Wrong email or password. Check the email address for typos.",
    "email_unconfirmed": "Verify your email first: open the confirmation link sent to {email}.",
    "already_registered": "This email is already registered. Use Login or Forgot password.",
    "invalid_email": "This email address is not valid. Check it for typos.",
    "rate_limited": "Too many attempts - try again later.",
    "network": "Cannot reach the server - check your connection.",
}


def describe_auth_error(exc: BaseException) -> str:
    """A catalog-ready sentence for a failed auth call (raw text when unknown)."""
    return _DESCRIPTIONS.get(auth_error_kind(exc)) or (str(exc) or exc.__class__.__name__)
