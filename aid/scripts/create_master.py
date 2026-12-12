import getpass
import sys

from dotenv import load_dotenv
from sqlalchemy import select

from aid.auth.password import hash_password, validate_password
from aid.db import database
from aid.db.models import User

# 첫 마스터 계정을 만드는 1회용 스크립트 (AID 루트에서 python -m aid.scripts.create_master)
# .env의 DATABASE_URL이 가리키는 DB에 만든다. 테이블이 없으면 함께 만든다.


def create_master(session, username: str, password: str) -> User:
    """마스터 계정을 만들어 저장하고 돌려준다. 아이디가 비었거나 중복이거나 비밀번호가 짧으면 ValueError."""
    username = username.strip()
    if not username:
        raise ValueError("아이디를 입력해 주세요.")
    validate_password(password)
    exists = session.scalar(select(User).where(User.username == username))
    if exists is not None:
        raise ValueError("이미 있는 아이디입니다.")
    user = User(username=username, password_hash=hash_password(password), role="master")
    session.add(user)
    session.commit()
    return user


def main() -> None:
    """DB에 연결하고(테이블이 없으면 생성) 아이디·비밀번호를 입력받아 마스터 계정을 만든다."""
    load_dotenv()
    try:
        database.init_db()
    except RuntimeError as error:
        print(error)
        sys.exit(1)

    username = input("마스터 아이디: ")
    password = getpass.getpass("비밀번호: ")
    confirm = getpass.getpass("비밀번호 확인: ")
    if password != confirm:
        print("비밀번호가 일치하지 않습니다.")
        sys.exit(1)

    session = database.SessionLocal()
    try:
        user = create_master(session, username, password)
        print(f"마스터 계정을 만들었습니다: {user.username}")
    except ValueError as error:
        print(error)
        sys.exit(1)
    finally:
        session.close()


if __name__ == "__main__":
    main()
