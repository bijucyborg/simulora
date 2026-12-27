"""Encryption of stored keys."""
from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr

from .config import Settings


class SecretError(Exception):
    pass


def _fernet(settings: Settings) -> Fernet:
    try:
        return Fernet(settings.secret_key.get_secret_value())
    except ValueError:
        raise SecretError("SECRET_KEY is missing or not valid, so keys cannot be stored. See .env.example.") from None


def encrypt(settings: Settings, value: SecretStr) -> bytes:
    return _fernet(settings).encrypt(value.get_secret_value().encode())


def decrypt(settings: Settings, value: bytes) -> SecretStr:
    try:
        return SecretStr(_fernet(settings).decrypt(value).decode())
    except InvalidToken:
        raise SecretError("The stored key cannot be read because SECRET_KEY has changed. Enter it again.") from None
