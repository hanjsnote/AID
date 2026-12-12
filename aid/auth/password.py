from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# 비밀번호 해시 만들기, 맞는지 확인하기, 길이 검사를 모아 둔 파일.
# argon2는 이 파일에서만 쓴다. 해시 방식을 바꿀 때 이 파일만 고치면 된다.

MIN_PASSWORD_LENGTH = 8

_hasher = PasswordHasher()


def hash_password(plain: str) -> str:
    """비밀번호 원문을 argon2id 해시 문자열로 바꿔 돌려준다. (DB에는 이 값만 저장한다)"""
    return _hasher.hash(plain)


def verify_password(password_hash: str, plain: str) -> bool:
    """입력한 비밀번호가 저장된 해시와 맞으면 True, 아니면 False를 돌려준다.

    비밀번호 불일치(VerificationError 계열)와 해시 형식 오류(InvalidHashError)를
    모두 False로 처리하므로 예외를 밖으로 던지지 않는다.
    """
    try:
        return _hasher.verify(password_hash, plain)
    except (VerificationError, InvalidHashError):
        return False


def validate_password(plain: str) -> None:
    """비밀번호가 8자 이상인지 검사한다. 짧으면 ValueError를 낸다."""
    if len(plain) < MIN_PASSWORD_LENGTH:
        raise ValueError("비밀번호는 8자 이상이어야 합니다.")
