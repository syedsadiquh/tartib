"""Authenticated encryption for integration secrets stored in PostgreSQL (IN-01).

Secrets at rest are sealed with **AES-256-GCM** under a key derived (HKDF-SHA256) from the
operator-managed ``APP_ENCRYPTION_KEY``. The app owns no asymmetric keys at all — no RSA, no
elliptic-curve keypair is generated, stored or verified here — so nothing in this module is
exposed to Shor's algorithm; AES-256 keeps a 128-bit margin against Grover's search (D-77,
NIST IR 8547). Values written before D-77 are legacy Fernet tokens (AES-128-CBC + HMAC-SHA256)
and still decrypt; they are rewritten as ``v2`` on the next write.
"""

from __future__ import annotations

import base64
import binascii
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from scheduler.config import get_env
from scheduler.constants import (
    SECRET_CIPHERTEXT_PREFIX,
    SECRET_KEY_BYTES,
    SECRET_NONCE_BYTES,
)


class CryptoConfigurationError(RuntimeError):
    """The encryption key is absent or invalid."""


class SecretDecryptionError(RuntimeError):
    """Ciphertext cannot be decrypted with the configured application key."""


def _hkdf_info() -> bytes:
    """Domain separation for the first AES key derived from the master key."""
    return b"tartib/secret/v1"


def _fernet() -> Fernet:
    """Parse the operator key; also the reader for pre-D-77 ciphertext."""
    key = get_env().APP_ENCRYPTION_KEY
    if not key:
        raise CryptoConfigurationError("APP_ENCRYPTION_KEY is required to access stored secrets")
    try:
        cipher = Fernet(key.encode("ascii"))
    except (UnicodeEncodeError, ValueError) as exc:
        raise CryptoConfigurationError("APP_ENCRYPTION_KEY is not a valid Fernet key") from exc
    return cipher


def _master_key() -> bytes:
    """Raw 32 bytes behind the base64 key, validated by the Fernet key parser."""
    _fernet()
    raw = base64.urlsafe_b64decode(get_env().APP_ENCRYPTION_KEY.encode("ascii"))
    if len(raw) != SECRET_KEY_BYTES:
        raise CryptoConfigurationError("APP_ENCRYPTION_KEY is not a valid Fernet key")
    return raw


def _aes_key() -> bytes:
    """Derive the AES-256-GCM key so the stored ciphertext is never the key itself."""
    return HKDF(
        algorithm=hashes.SHA256(),
        length=SECRET_KEY_BYTES,
        salt=None,
        info=_hkdf_info(),
    ).derive(_master_key())


def encrypt(value: bytes) -> bytes:
    """Seal plaintext bytes with a fresh nonce; returns ``v2 || nonce || ciphertext``."""
    nonce = secrets.token_bytes(SECRET_NONCE_BYTES)
    return SECRET_CIPHERTEXT_PREFIX + nonce + AESGCM(_aes_key()).encrypt(nonce, value, None)


def decrypt(value: bytes) -> bytes:
    """Open ``v2`` ciphertext, falling back to legacy Fernet, with safe errors either way."""
    if value.startswith(SECRET_CIPHERTEXT_PREFIX):
        body = value[len(SECRET_CIPHERTEXT_PREFIX) :]
        if len(body) <= SECRET_NONCE_BYTES:
            raise SecretDecryptionError("Stored secret cannot be decrypted with APP_ENCRYPTION_KEY")
        try:
            return AESGCM(_aes_key()).decrypt(
                body[:SECRET_NONCE_BYTES], body[SECRET_NONCE_BYTES:], None
            )
        except InvalidTag as exc:
            raise SecretDecryptionError(
                "Stored secret cannot be decrypted with APP_ENCRYPTION_KEY"
            ) from exc
    try:
        return _fernet().decrypt(value)
    except (InvalidToken, binascii.Error) as exc:
        raise SecretDecryptionError(
            "Stored secret cannot be decrypted with APP_ENCRYPTION_KEY"
        ) from exc


def is_legacy(value: bytes) -> bool:
    """True for a Fernet token written before D-77, so a caller can re-encrypt it on write."""
    return not value.startswith(SECRET_CIPHERTEXT_PREFIX)
