import pytest

from aid.auth.password import hash_password, validate_password, verify_password

# 비밀번호 해시 만들기, 확인하기, 길이 검사를 확인하는 테스트

# "test1234"를 해시하면 "$argon2id$"로 시작하고 원문과 다른지 확인
def test_hash_password_returns_argon2id():
    result = hash_password("test1234")
    assert result.startswith("$argon2id$")
    assert result != "test1234"


# 같은 비밀번호를 두 번 해시하면 결과가 서로 다른지(솔트) 확인
def test_hash_password_differs_each_time():
    assert hash_password("test1234") != hash_password("test1234")


# 맞는 비밀번호를 넣으면 True가 나오는지 확인
def test_verify_password_correct():
    assert verify_password(hash_password("test1234"), "test1234") is True


# 틀린 비밀번호를 넣으면 예외 없이 False가 나오는지 확인
def test_verify_password_wrong():
    assert verify_password(hash_password("test1234"), "wrong123") is False


# 해시 형식이 아닌 문자열을 넣어도 예외 없이 False가 나오는지 확인
def test_verify_password_invalid_hash():
    assert verify_password("not-a-hash", "test1234") is False


# 8자 비밀번호는 예외 없이 통과하는지 확인
def test_validate_password_accepts_8_chars():
    validate_password("12345678")


# 7자 비밀번호는 ValueError가 나는지 확인
def test_validate_password_rejects_7_chars():
    with pytest.raises(ValueError):
        validate_password("1234567")


# 빈 비밀번호는 ValueError가 나는지 확인
def test_validate_password_rejects_empty():
    with pytest.raises(ValueError):
        validate_password("")
