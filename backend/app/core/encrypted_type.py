from sqlalchemy.engine import Dialect
from sqlalchemy.types import Text, TypeDecorator

from app.core.encryption import decrypt, encrypt


class EncryptedString(TypeDecorator[str]):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect: Dialect) -> str | None:
        del dialect
        if value is None:
            return None
        return encrypt(value)

    def process_result_value(self, value: str | None, dialect: Dialect) -> str | None:
        del dialect
        if value is None:
            return None
        return decrypt(value)
