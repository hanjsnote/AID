import pytest

from cryptography.fernet import Fernet, InvalidToken
from aid.engine.pattern_crypto import encrypt_bytes, decrypt_bytes

# 패턴 파일 암호화, 복호화 테스트

# 암호화한 바이트를 같은 키로 복호화하면 원래 바이트로 돌아오는지 확인
def test_decrypt_returns_original_bytes():
    key = Fernet.generate_key()
    original = "패턴표 리스트".encode()

    encrypted = encrypt_bytes(original, key)

    assert decrypt_bytes(encrypted, key) == original

# 암호화한 결과에 원래 글이 그대로 보이지 않는지 확인
def test_encrypted_bytes_differ_from_original():
    key = Fernet.generate_key()
    original = "패턴표 리스트".encode()

    encrypted = encrypt_bytes(original, key)

    assert original not in encrypted

# 다른 키로 복호화하면 InvalidToken 에러가 나는지 확인
def test_decrypt_with_wrong_key_raises():
    key = Fernet.generate_key()
    other_key = Fernet.generate_key()
    original = "패턴표 리스트".encode()

    encrypted = encrypt_bytes(original, key)

    with pytest.raises(InvalidToken):
        decrypt_bytes(encrypted, other_key)

