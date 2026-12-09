"""Supabase client factory for Vector Drift.

All Supabase access goes through this module so that:
* credentials come only from environment variables (never hard-coded secrets);
* a single client instance is shared across the account subsystem.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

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
    return create_client(get_supabase_url(), get_supabase_anon_key(), options=options)


def is_configured() -> bool:
    if not cloud_support_available():
        return False
    try:
        get_supabase_url()
        get_supabase_anon_key()
    except RuntimeError:
        return False
    return True
