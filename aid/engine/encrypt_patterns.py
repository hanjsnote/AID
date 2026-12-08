import os

from dotenv import load_dotenv

from aid.engine.pattern_crypto import encrypt_bytes, decrypt_bytes
from aid.engine.pattern_engine import EXCEL_PATH, ENCRYPTED_PATH

# 평문 패턴 엑셀을 암호화해 aid/encrypted/patterns.enc로 저장하는 스크립트
# 패턴표가 바뀔 때만 AID 루트에서 실행: python -m aid.engine.encrypt_patterns


def main() -> None:
    """평문 엑셀을 암호화해 저장하고, 다시 복호화해 원본과 같은지 확인한다"""
    load_dotenv()
    key = os.getenv("PATTERN_KEY")
    if not key:
        raise SystemExit("PATTERN_KEY가 .env에 없음")

    original = EXCEL_PATH.read_bytes()
    encrypted = encrypt_bytes(original, key)

    ENCRYPTED_PATH.parent.mkdir(parents=True, exist_ok=True)
    ENCRYPTED_PATH.write_bytes(encrypted)

    if decrypt_bytes(ENCRYPTED_PATH.read_bytes(), key) != original:
        raise SystemExit("복호화 결과가 원본과 다름")

    print(f"암호화 완료: {ENCRYPTED_PATH.name} ({len(encrypted):,} bytes)")


if __name__ == "__main__":
    main()