"""
Тесты app/services/auth.py: хеширование пароля (bcrypt напрямую, без passlib —
см. комментарий в начале app/services/auth.py про причину) и выдача/проверка
JWT (PyJWT). Логика JWT-части реально прогонялась в песочнице разработки
(PyJWT был доступен офлайн); bcrypt-часть не была прогнана в песочнице
(bcrypt недоступен офлайн), но не зависит от внешнего сервиса и должна
заработать сразу при наличии пакета `bcrypt` из requirements.txt.
"""
import uuid

import pytest

from app.services.auth import (
    TokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_hash_password_produces_different_hash_each_time():
    h1 = hash_password("secret123")
    h2 = hash_password("secret123")
    # bcrypt использует случайную соль — хеши одного пароля не совпадают
    assert h1 != h2


def test_verify_password_correct():
    hashed = hash_password("my-strong-password")
    assert verify_password("my-strong-password", hashed) is True


def test_verify_password_incorrect():
    hashed = hash_password("my-strong-password")
    assert verify_password("wrong-password", hashed) is False


def test_create_and_decode_access_token_roundtrip():
    user_id = uuid.uuid4()
    token = create_access_token(user_id, "admin")
    payload = decode_access_token(token)

    assert payload["sub"] == str(user_id)
    assert payload["role"] == "admin"


def test_decode_invalid_token_raises_token_error():
    with pytest.raises(TokenError):
        decode_access_token("not-a-valid-jwt")


def test_decode_tampered_token_raises_token_error():
    user_id = uuid.uuid4()
    token = create_access_token(user_id, "admin")
    tampered = token[:-3] + ("aaa" if not token.endswith("aaa") else "bbb")
    with pytest.raises(TokenError):
        decode_access_token(tampered)
