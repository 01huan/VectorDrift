"""Supabase client factory for Vector Drift.

All Supabase access goes through this module so that:
* credentials come only from environment variables (never hard-coded secrets);
* a single client instance is shared across the account subsystem.
"""

from __future__ import annotations

import logging
import os
import threading
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)

# The cloud SDKs are optional: without them the game runs in guest mode.
try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - exercised by tests/test_optional_cloud_deps.py
    load_dotenv = None

try:
    from supabase import Client, ClientOptions, create_client
except ImportError:  # pragma: no cover - exercised by tests/test_optional_cloud_deps.py
    Client = None
    ClientOptions = None
    create_client = None


def _load_env() -> None:
    if load_dotenv is None:
        return
    root = Path(__file__).resolve().parents[2]
    env_file = root / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False)
    load_dotenv(override=False)


_load_env()

from .supabase_config import SUPABASE_URL, SUPABASE_KEY, SUPABASE_ANON_KEY


def get_supabase_url() -> str:
    url = os.getenv("SUPABASE_URL", SUPABASE_URL)
    if not url:
        raise RuntimeError("SUPABASE_URL is not set (check .env)")
    return url.strip()


def get_supabase_anon_key() -> str:
    key = os.getenv("SUPABASE_KEY") or os.getenv("SUPABASE_ANON_KEY", SUPABASE_KEY or SUPABASE_ANON_KEY)
    if not key:
        raise RuntimeError("SUPABASE_KEY / SUPABASE_ANON_KEY is not set (check .env)")
    return key.strip()


def cloud_support_available() -> bool:
    """True when the optional Supabase SDK is installed."""
    return create_client is not None and ClientOptions is not None


# Set once the player signs out.  The SDK only emits SIGNED_OUT when its
# revoke call reaches the server; an offline sign-out leaves the in-memory
# session (and its refresh timer) alive, and a later refresh would otherwise
# save the session back to disk - silently logging the player in again.
_signed_out = threading.Event()


def note_signed_out() -> None:
    """Stop saving SDK sessions after a local sign-out."""
    _signed_out.set()


def note_signed_in() -> None:
    """Allow saving SDK sessions again after a successful sign-in.

    Called by the account manager, not by the SDK's SIGNED_IN event: an SDK
    sign-in that the app discarded (a sign-out won meanwhile) must not
    re-enable persistence.
    """
    _signed_out.clear()


def _keep_session_saved(client: Client) -> None:
    """Write the session to disk whenever the SDK refreshes it.

    supabase_auth renews the access token in the background and rotates the
    refresh token; the rotated token then exists only in memory.  If it is not
    saved, the copy on disk is already invalid at the next launch and the
    player is logged out even though nothing is wrong with their account.
    """
    try:
        from .session_manager import SessionManager

        sessions = SessionManager()

        def on_change(event, session) -> None:
            try:
                if event == "SIGNED_OUT":
                    note_signed_out()
                    sessions.clear()
                    return
                if session is None:
                    return
                access = getattr(session, "access_token", None)
                refresh = getattr(session, "refresh_token", None)
                if not access or not refresh:
                    return
                user = getattr(session, "user", None)
                # merge, not load+save: the SDK thread and the game thread may
                # touch the file at the same time (see SessionManager.merge).
                sessions.merge(
                    unless=_signed_out.is_set,
                    access_token=access,
                    refresh_token=refresh,
                    user_id=getattr(user, "id", None) if user is not None else None,
                    email=getattr(user, "email", None) if user is not None else None,
                )
            except Exception:  # noqa: BLE001 - a disk error must not break auth
                log.warning("could not save the refreshed session", exc_info=True)

        client.auth.on_auth_state_change(on_change)
    except Exception:  # noqa: BLE001 - older SDKs without the hook keep working
        log.debug("auth session persistence is unavailable", exc_info=True)


@lru_cache(maxsize=1)
def get_client() -> Client:
    if not cloud_support_available():
        raise RuntimeError(
            "Supabase support is not installed (pip install supabase)")
    import httpx

    options = ClientOptions(
        httpx_client=httpx.Client(timeout=10.0),
        postgrest_client_timeout=10,
        storage_client_timeout=10,
        function_client_timeout=10,
    )
    client = create_client(get_supabase_url(), get_supabase_anon_key(), options=options)
    _keep_session_saved(client)
    return client


def is_configured() -> bool:
    if not cloud_support_available():
        return False
    try:
        get_supabase_url()
        get_supabase_anon_key()
    except RuntimeError:
        return False
    return True
