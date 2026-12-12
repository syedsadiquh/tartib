"""IN-01/D-77 secrets at rest: AES-256-GCM, legacy Fernet reads, wrong-key failures."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

import scheduler.integrations.crypto as crypto
from scheduler.constants import SECRET_CIPHERTEXT_PREFIX, SECRET_NONCE_BYTES


def _use_key(monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    monkeypatch.setattr(crypto, "get_env", lambda: SimpleNamespace(APP_ENCRYPTION_KEY=key))


def test_round_trip_is_aes_gcm_with_a_fresh_nonce(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_key(monkeypatch, Fernet.generate_key().decode("ascii"))

    first = crypto.encrypt(b"integration-secret")
    second = crypto.encrypt(b"integration-secret")

    assert first.startswith(SECRET_CIPHERTEXT_PREFIX)
    assert first[len(SECRET_CIPHERTEXT_PREFIX) + SECRET_NONCE_BYTES :] != b"integration-secret"
    assert first != second, "every seal must use a new nonce"
    assert crypto.decrypt(first) == b"integration-secret"
    assert crypto.decrypt(second) == b"integration-secret"
    assert not crypto.is_legacy(first)


def test_legacy_fernet_ciphertext_still_decrypts(monkeypatch: pytest.MonkeyPatch) -> None:
    key = Fernet.generate_key()
    _use_key(monkeypatch, key.decode("ascii"))
    legacy = Fernet(key).encrypt(b"pre-d77-secret")

    assert crypto.is_legacy(legacy)
    assert crypto.decrypt(legacy) == b"pre-d77-secret"
    assert crypto.encrypt(crypto.decrypt(legacy)).startswith(SECRET_CIPHERTEXT_PREFIX)


def test_empty_or_invalid_encryption_key_has_a_clear_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use_key(monkeypatch, "")
    with pytest.raises(crypto.CryptoConfigurationError, match="APP_ENCRYPTION_KEY is required"):
        crypto.encrypt(b"secret")

    _use_key(monkeypatch, "not-a-fernet-key")
    with pytest.raises(crypto.CryptoConfigurationError, match="not a valid Fernet key"):
        crypto.encrypt(b"secret")


def test_wrong_key_decryption_has_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_key(monkeypatch, Fernet.generate_key().decode("ascii"))
    ciphertext = crypto.encrypt(b"secret")

    _use_key(monkeypatch, Fernet.generate_key().decode("ascii"))
    with pytest.raises(crypto.SecretDecryptionError, match="cannot be decrypted"):
        crypto.decrypt(ciphertext)


def test_tampered_or_truncated_ciphertext_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    _use_key(monkeypatch, Fernet.generate_key().decode("ascii"))
    ciphertext = crypto.encrypt(b"secret")
    flipped = ciphertext[:-1] + bytes([ciphertext[-1] ^ 0x01])

    with pytest.raises(crypto.SecretDecryptionError, match="cannot be decrypted"):
        crypto.decrypt(flipped)
    with pytest.raises(crypto.SecretDecryptionError, match="cannot be decrypted"):
        crypto.decrypt(ciphertext[: len(SECRET_CIPHERTEXT_PREFIX) + SECRET_NONCE_BYTES])
