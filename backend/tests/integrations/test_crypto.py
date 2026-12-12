"""IN-01 Fernet encryption with explicit configuration and wrong-key failures."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet

import scheduler.integrations.crypto as crypto


def test_fernet_round_trip(monkeypatch: pytest.MonkeyPatch) -> None:
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(crypto, "get_env", lambda: SimpleNamespace(APP_ENCRYPTION_KEY=key))

    ciphertext = crypto.encrypt(b"integration-secret")

    assert ciphertext != b"integration-secret"
    assert crypto.decrypt(ciphertext) == b"integration-secret"


def test_empty_or_invalid_encryption_key_has_a_clear_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(crypto, "get_env", lambda: SimpleNamespace(APP_ENCRYPTION_KEY=""))
    with pytest.raises(crypto.CryptoConfigurationError, match="APP_ENCRYPTION_KEY is required"):
        crypto.encrypt(b"secret")

    monkeypatch.setattr(
        crypto, "get_env", lambda: SimpleNamespace(APP_ENCRYPTION_KEY="not-a-fernet-key")
    )
    with pytest.raises(crypto.CryptoConfigurationError, match="not a valid Fernet key"):
        crypto.encrypt(b"secret")


def test_wrong_key_decryption_has_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    ciphertext = Fernet(Fernet.generate_key()).encrypt(b"secret")
    wrong_key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(crypto, "get_env", lambda: SimpleNamespace(APP_ENCRYPTION_KEY=wrong_key))

    with pytest.raises(crypto.SecretDecryptionError, match="cannot be decrypted"):
        crypto.decrypt(ciphertext)
