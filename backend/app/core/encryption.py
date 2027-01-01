from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import settings


class EncryptionNotConfigured(RuntimeError):
    pass


class DecryptionError(ValueError):
    pass


def _fernet() -> MultiFernet:
    keys = [key.strip() for key in settings.ENCRYPTION_KEYS.split(",") if key.strip()]
    if not keys:
        raise EncryptionNotConfigured("ENCRYPTION_KEYS is not configured.")

    try:
        fernets = [Fernet(key.encode("ascii")) for key in keys]
    except UnicodeEncodeError, ValueError:
        raise EncryptionNotConfigured(
            "ENCRYPTION_KEYS contains an invalid key."
        ) from None
    return MultiFernet(fernets)


def encrypt(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode("ascii")


def decrypt(token: str) -> str:
    try:
        plaintext = _fernet().decrypt(token.encode("ascii"))
        return plaintext.decode()
    except EncryptionNotConfigured:
        raise
    except (InvalidToken, UnicodeDecodeError, UnicodeEncodeError, ValueError) as exc:
        raise DecryptionError("Unable to decrypt encrypted value.") from exc


def rotate(token: str) -> str:
    try:
        return _fernet().rotate(token.encode("ascii")).decode("ascii")
    except EncryptionNotConfigured:
        raise
    except (InvalidToken, UnicodeEncodeError, ValueError) as exc:
        raise DecryptionError("Unable to decrypt encrypted value.") from exc
