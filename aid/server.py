import os

from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager

from aid.engine.pattern_engine import get_patterns
from aid.db.database import init_db
from aid.auth.router import router as auth_router
from aid.messages.router import router as messages_router
from aid.diagnoses.router import router as diagnoses_router
from aid.insights.router import router as insights_router
from aid.admin.router import router as admin_router
from aid.report.router import router as report_router

# 프론트의 요청을 받아 답장을 돌려주는 서버 파일

load_dotenv()

def is_docs_enabled() -> bool:
    """ENABLE_DOCS가 "true"일 때만 API 문서 화면(/docs)을 켠다"""
    return os.getenv("ENABLE_DOCS") == "true"

@asynccontextmanager
async def lifespan(app: FastAPI):
    """서버가 켜질 때 패턴표를 미리 읽고, DB에 없는 테이블을 만든다"""
    get_patterns()
    init_db()
    yield

DOCS_ENABLED = is_docs_enabled()

app = FastAPI(
    lifespan=lifespan,
    docs_url="/docs" if DOCS_ENABLED else None,
    redoc_url=None,
    openapi_url="/openapi.json" if DOCS_ENABLED else None,
)

DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"

app.include_router(auth_router)
app.include_router(messages_router)
app.include_router(diagnoses_router)
app.include_router(insights_router)
app.include_router(admin_router)
app.include_router(report_router)

# 빌드한 화면 파일이 있으면 "/" 주소에서 제공
if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=DIST_DIR, html=True), name="frontend")
