import os

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# DB 연결(엔진), 세션, 모든 테이블의 부모 클래스(Base)를 만들어 주는 파일

class Base(DeclarativeBase):
    """모든 테이블 모델이 상속받는 부모 클래스"""

# 엔진에는 서버가 켜질 때(init_db) 연결한다. 그래야 DATABASE_URL 없이도 import 할 수 있다.
SessionLocal = sessionmaker(autoflush=False, expire_on_commit=False)
engine: Engine | None = None

def normalize_url(url: str) -> str:
    """Neon의 postgresql:// 주소를 psycopg 드라이버용 주소로 바꿈 (뒤의 쿼리는 그대로)"""
    prefix = "postgresql://"
    if url.startswith(prefix):
        return "postgresql+psycopg://" + url[len(prefix):]
    return url

def get_database_url() -> str:
    """환경 변수 DATABASE_URL을 읽음. 없으면 무엇이 없는지 알려 주는 에러를 냄"""
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL 환경 변수가 설정되지 않음")
    return url

def create_db_engine(url: str) -> Engine:
    """주소를 변환해 DB 엔진을 만듦 (잠들었다 깬 연결은 pool_pre_ping으로 다시 확인)"""
    return create_engine(normalize_url(url), pool_pre_ping=True)

def init_db() -> None:
    """엔진을 만들어 세션에 연결하고, 없는 테이블을 만듦"""
    global engine
    engine = create_db_engine(get_database_url())
    SessionLocal.configure(bind=engine)
    from aid.db import models  # noqa: F401  (테이블 정의를 Base에 등록. 위에서 import하면 순환 import가 됨)
    Base.metadata.create_all(engine)

def get_db():
    """요청마다 DB 세션을 하나 주고, 끝나면 반드시 닫음 (FastAPI 의존성)"""
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
