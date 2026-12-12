"""Fernet encryption for values persisted by secret-bearing integrations."""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

from scheduler.config import get_env


class CryptoConfigurationError(RuntimeError):
    """The encryption key is absent or invalid."""


class SecretDecryptionError(RuntimeError):
    """Ciphertext cannot be decrypted with the configured application key."""


def _fernet() -> Fernet:
    """Build the cipher from the operator-managed environment master key."""
    key = get_env().APP_ENCRYPTION_KEY
    if not key:
        raise CryptoConfigurationError("APP_ENCRYPTION_KEY is required to access stored secrets")
    try:
        return Fernet(key.encode("ascii"))
    except (UnicodeEncodeError, ValueError) as exc:
        raise CryptoConfigurationError("APP_ENCRYPTION_KEY is not a valid Fernet key") from exc


def encrypt(value: bytes) -> bytes:
    """Encrypt plaintext bytes with the configured Fernet key."""
    return _fernet().encrypt(value)


def decrypt(value: bytes) -> bytes:
    """Decrypt ciphertext, reporting a safe error when the key does not match."""
    try:
        return _fernet().decrypt(value)
    except InvalidToken as exc:
        raise SecretDecryptionError(
            "Stored secret cannot be decrypted with APP_ENCRYPTION_KEY"
        ) from exc
