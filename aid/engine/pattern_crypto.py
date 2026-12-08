from cryptography.fernet import Fernet

# 패턴 파일을 키 하나로 암호화하고 복호화하는 파일


def encrypt_bytes(data: bytes, key: bytes | str) -> bytes:
    """바이트를 키로 암호화한다"""
    return Fernet(key).encrypt(data)


def decrypt_bytes(token: bytes, key: bytes | str) -> bytes:
    """암호화된 바이트를 키로 복호화한다. 키가 틀리거나 파일이 바뀌었으면 InvalidToken 에러가 난다"""
    return Fernet(key).decrypt(token)