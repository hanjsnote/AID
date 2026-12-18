# AID — AI 마케팅 진단 비서

광고 지표 변화를 말하거나 광고 보고서(엑셀·PDF)를 올리면, 사람이 만든 패턴표(인사이트) 를 근거로 진단하고, 실행 결과(효과 있음/없음)를 모아 인사이트를 검증하는 서비스

배포 주소: https://aid-86cg.onrender.com (계정이 있어야 이용 가능한 내부용 서비스)


## 목차
프로젝트 소개
기술 스택
시스템 아키텍처
주요 기능
화면 구성
API 명세서
ERD
배포 및 인프라
기술적 의사결정
트러블슈팅
프로젝트 구조
테스트
회고


## 프로젝트 소개
<!-- 직접 작성 -->
항목	내용
개발 기간	2026.11 ~ 2026.12
개발 인원	1명
목표 


## 기술 스택
### Backend
분류	기술
Language	Python 3.14
Framework	FastAPI, Uvicorn, Pydantic
ORM / DB Driver	SQLAlchemy 2.1 (동기), psycopg 3
Database	PostgreSQL (Neon), 테스트는 SQLite in-memory
AI	OpenAI Responses API (Structured Outputs, JSON Schema strict)
보고서 읽기	openpyxl (엑셀), pdfplumber (PDF)
보안	argon2-cffi (비밀번호 해시), cryptography (패턴표 암호화)
Test	pytest (557개)


### Frontend
분류	기술
Language	TypeScript
Library	React
Build	Vite
Style	CSS (반응형, 360px 대응)


### Infra & DevOps
분류	기술
배포	Render (Web Service, 무료)
DB 호스팅	Neon (PostgreSQL, production / dev 브랜치 분리)
CDN / 프록시	Cloudflare (Render 앞단)
CI/CD	GitHub → Render Auto-Deploy (main 브랜치)
협업 / 형상 관리	Git, GitHub (Git Flow 변형: feature/* → dev → main)
개발 도구	VS Code, Claude Code (에이전트 기반 구현)


### 시스템 아키텍처
<img width="1257" height="832" alt="image" src="https://github.com/user-attachments/assets/209cfdfd-3184-4180-978d-d29ab5e053cb" />

서버 1대가 API와 React 빌드 결과를 함께 제공 → CORS 설정 불필요, 화면 경로는 항상 /(쿼리로 화면 구분)라 SPA fallback 불필요
GPT는 "읽기"만, 판단·계산은 Python: GPT는 문장에서 지표 방향을 뽑거나 보고서 표의 위치(좌표)만 알려 주고, 숫자 계산·패턴 매칭은 Python 규칙으로 처리 → 같은 입력이면 같은 결과, pytest로 검증 가능
패턴표는 GPT에 넘기지 않고, DB에도 패턴 ID만 저장

**채팅 진단 흐름**
<img width="1121" height="509" alt="image" src="https://github.com/user-attachments/assets/8b5608cb-1fb4-44eb-8d9e-fb7b2e48477a" />

**보고서 분석 흐름**
<img width="1131" height="187" alt="image" src="https://github.com/user-attachments/assets/6c85894b-f64c-4146-b84f-4955a2a1390b" />

