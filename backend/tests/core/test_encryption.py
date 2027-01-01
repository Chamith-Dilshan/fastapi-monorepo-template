import pytest
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.dialects import postgresql

from app.core.config import settings
from app.core.encrypted_type import EncryptedString
from app.core.encryption import (
    DecryptionError,
    EncryptionNotConfigured,
    decrypt,
    encrypt,
    rotate,
)


def _key() -> str:
    return Fernet.generate_key().decode("ascii")


def test_encryption_round_trip(monkeypatch):
    monkeypatch.setattr(settings, "ENCRYPTION_KEYS", _key())

    encrypted = encrypt("api credential")

    assert encrypted != "api credential"
    assert decrypt(encrypted) == "api credential"


def test_old_key_decrypts_and_rotate_uses_the_newest_key(monkeypatch):
    old_key = _key()
    new_key = _key()
    monkeypatch.setattr(settings, "ENCRYPTION_KEYS", old_key)
    encrypted_with_old_key = encrypt("credential")

    monkeypatch.setattr(settings, "ENCRYPTION_KEYS", f"{new_key},{old_key}")
    assert decrypt(encrypted_with_old_key) == "credential"

    rotated = rotate(encrypted_with_old_key)
    assert decrypt(rotated) == "credential"
    with pytest.raises(InvalidToken):
        Fernet(old_key.encode("ascii")).decrypt(rotated.encode("ascii"))


@pytest.mark.parametrize("mutation", ["tampered", "truncated"])
def test_tampered_or_truncated_tokens_are_rejected(monkeypatch, mutation):
    monkeypatch.setattr(settings, "ENCRYPTION_KEYS", _key())
    token = encrypt("credential")
    if mutation == "tampered":
        token = f"{token[:-2]}AA"
    else:
        token = token[:-8]

    with pytest.raises(DecryptionError) as error:
        decrypt(token)

    assert token not in str(error.value)


@pytest.mark.parametrize("operation", [encrypt, decrypt, rotate])
def test_encryption_operations_require_configured_keys(monkeypatch, operation):
    monkeypatch.setattr(settings, "ENCRYPTION_KEYS", "")

    with pytest.raises(EncryptionNotConfigured):
        operation("value")


def test_invalid_configured_fernet_key_fails_clearly(monkeypatch):
    monkeypatch.setattr(settings, "ENCRYPTION_KEYS", "not-a-fernet-key")

    with pytest.raises(EncryptionNotConfigured, match="invalid key"):
        encrypt("value")


def test_encrypted_string_type_converts_values_and_preserves_null(monkeypatch):
    monkeypatch.setattr(settings, "ENCRYPTION_KEYS", _key())
    encrypted_type = EncryptedString()
    dialect = postgresql.dialect()

    stored = encrypted_type.process_bind_param("value", dialect)

    assert stored is not None and stored != "value"
    assert encrypted_type.process_result_value(stored, dialect) == "value"
    assert encrypted_type.process_bind_param(None, dialect) is None
    assert encrypted_type.process_result_value(None, dialect) is None
