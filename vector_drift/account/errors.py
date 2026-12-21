"""Exceptions raised by the account subsystem."""


class AccountError(Exception):
    """Base class for account-related errors."""


class AuthenticationError(AccountError):
    """Raised when sign-in / sign-up fails."""


class ProfileError(AccountError):
    """Raised when reading/writing the player profile fails."""
