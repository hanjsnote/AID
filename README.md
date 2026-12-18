# AID — AI 마케팅 진단 서비스

광고 지표의 변화를 입력하거나 광고 보고서(Excel·PDF)를 업로드하면, 사람이 정리한 패턴표를 바탕으로 문제를 진단하고 개선 방향을 제안하는 서비스입니다.

배포 주소: https://aid-86cg.onrender.com
※ 계정이 있어야 이용할 수 있는 내부용 서비스입니다.
<br><br>

## 목차
- [프로젝트 소개](#프로젝트-소개)
- [기술 스택](#기술-스택)
- [시스템 아키텍처](#시스템-아키텍처)
- [주요 기능](#주요-기능)
- [화면 구성](#화면-구성-고객사-진단-내용-일부-가림)
- [API 명세서](#api-명세서)
- [ERD](#erd)
- [배포 및 인프라](#배포-및-인프라)
- [프로젝트 구조](#프로젝트-구조)
- [테스트](#테스트)
- [개발 기록](#개발-기록-블로그)
<br><br>

## 프로젝트 소개

개발 기간: 2026.11 ~ 2026.12<br>
개발 인원: 1명<br>
개발 형태: 시연용 프로젝트<br>
개발 목적:
마케팅 회사에서는 광고 성과를 분석하고 개선 방향을 제안할 때 담당자의 경험과 판단에 의존하는 경우가 있습니다. 이러한 진단 경험을 패턴으로 정리하고, 실제 실행 결과까지 기록할 수 있다면 어떤 인사이트가 유효했는지 확인하고 지속적으로 개선하는 데 활용할 수 있습니다.

AID는 광고 지표나 보고서를 입력하면 사전에 정리된 패턴표를 바탕으로 진단 결과를 제공하고, 사용자가 실제로 실행한 방안의 효과를 기록합니다. 이렇게 축적된 피드백은 패턴별 효과를 확인하고 인사이트를 개선하는 데 활용할 수 있습니다.
<br><br>

## 기술 스택
### Backend
| 분류 | 기술 |
| --- | --- |
| Language | Python 3.14 |
| Framework	|FastAPI, Uvicorn, Pydantic |
| ORM / DB Driver | SQLAlchemy 2.1 (동기), psycopg 3 |
| Database | PostgreSQL (Neon), 테스트는 SQLite in-memory |
| AI | OpenAI Responses API (Structured Outputs, JSON Schema strict) |
| 보고서 읽기 |	openpyxl (엑셀), pdfplumber (PDF) |
| 보안 | argon2-cffi (비밀번호 해시), cryptography (패턴표 암호화) |
| Test | pytest (557개) |


### Frontend
| 분류 | 기술 |
| --- | --- |
| Language | TypeScript |
| Library	| React |
| Build	| Vite |
| Style |	CSS (반응형, 360px 대응) |


### Infra & DevOps
| 분류 | 기술 |
| --- | --- |
| 배포 | Render (Web Service, 무료) |
| DB 호스팅 |	Neon (PostgreSQL, production / dev 브랜치 분리) |
| CDN / 프록시 | Cloudflare (Render 앞단) |
| CI/CD | GitHub → Render Auto-Deploy (main 브랜치) |
| 협업 / 형상 관리 | Git, GitHub (Git Flow 변형: feature/* → dev → main) |
| 개발 도구 |	VS Code, Claude Code (에이전트 기반 구현) |
<br><br>

## 시스템 아키텍처
<img width="1257" height="832" alt="image" src="https://github.com/user-attachments/assets/209cfdfd-3184-4180-978d-d29ab5e053cb" />

- 서버 1대가 API와 React 빌드 결과를 함께 제공 → CORS 설정 불필요, 화면 경로는 항상 /(쿼리로 화면 구분)라 SPA fallback 불필요
- GPT는 "읽기"만, 판단·계산은 Python: GPT는 문장에서 지표 방향을 뽑거나 보고서 표의 위치(좌표)만 알려 주고, 숫자 계산·패턴 매칭은 Python 규칙으로 처리 → 같은 입력이면 같은 결과, pytest로 검증 가능
- 패턴표는 GPT에 넘기지 않고, DB에도 패턴 ID만 저장

**채팅 진단 흐름**
<img width="1121" height="509" alt="image" src="https://github.com/user-attachments/assets/8b5608cb-1fb4-44eb-8d9e-fb7b2e48477a" />

**보고서 분석 흐름**
<img width="1131" height="187" alt="image" src="https://github.com/user-attachments/assets/6c85894b-f64c-4146-b84f-4955a2a1390b" />
<br><br>

## 주요 기능

### 1. 채팅 지표 진단
- "노출수 올랐고 클릭은 떨어졌어", "노출 82,104 → 102,158"처럼 자연어·수치 모두 이해
- 필수 지표 6개(노출수, 클릭수, CPC(클릭당 비용), 매체비, CTR(클릭률), CPM(1,000회 노출당 비용)) + 선택 지표 5개로 패턴 4,608개 중 1개 매칭
- 필수 지표가 빠지면 되묻고 이전 말과 합쳐 진단, 같은 지표가 상충하거나 변동이 없으면 보류
- 진단이 끝나면 다음 지표는 새 진단으로 처리(이전 진단 지표가 섞이지 않도록 추출 범위 제한)

### 2. 보고서 업로드 · AI 분석 인사이트
- 채팅 입력창 [+]로 엑셀(.xlsx) · PDF 업로드 → 결과 카드 한 번에 출력
- 매체별·전체 단위로 패턴 진단 카드 + 원값 표(전주/이번 주/방향, 계산값 표시)
- 일별 보고서는 월~일 주 단위로 합산해 마지막 완전한 주와 직전 주 비교
- 같은 데이터가 있는 다른 표(증감분 표 등)와 값으로 대조해 검증 ✓ / 경고 표시
- 진단할 수 없는 단위는 이유와 함께 표시(비용 0, 데이터 없음 등)
- 소재·키워드 표 기반 AI 참고 의견(패턴 미적용) + 보고서 담당자 의견 원문

### 3. 실행 목록 · 효과 피드백
- 진단 중 실제로 실행할 것만 [실행 목록에 추가] → 나중에 효과 있음 / 효과 없음 선택
- 잘못 누른 효과는 마스터만 되돌리기 가능
- [대화 보기]로 해당 진단 카드까지 이동·강조

### 4. 인사이트 통계
- 효과를 누른 진단만 패턴별로 집계(효과 확인 / 효과 있음 / 효과 없음)
- 열 클릭 정렬, 페이지네이션 → 효과 낮은 인사이트를 찾아 패턴표 개선

### 5. 계정 · 권한
- 마스터가 직원 계정 발급 · 비활성화 · 재활성화(삭제 대신 비활성화로 통계 유지)
- 서버 세션 + HttpOnly 쿠키 로그인, 비밀번호는 본인만 변경(다른 기기 자동 로그아웃)
- 직원은 본인 데이터만, 마스터도 직원 채팅은 볼 수 없음

### 6. 사용 한도 · 보안
- 사용자별 1시간 100점 사용 한도(채팅 5점, 보고서 10점 + 패턴 카드당 5점) → GPT 비용과 패턴표 대량 노출 방지
- 패턴표 암호화 저장, IP 기준 로그인 시도 제한(10회/20분, CF-Connecting-IP), 배포 환경 /docs 비활성화
<br><br>

## 화면 구성 (고객사, 진단 내용 일부 가림)
**로그인**
<img width="1245" height="913" alt="image" src="https://github.com/user-attachments/assets/49cb0eb6-e086-49d5-bb28-36495c9dbc10" />

**채팅 진단**
<img width="1405" height="920" alt="image" src="https://github.com/user-attachments/assets/d67acf99-71fe-4635-8fb3-d4f1205c9fed" />

**보고서 분석 결과**
<img width="1237" height="878" alt="image" src="https://github.com/user-attachments/assets/4878543b-1cea-4912-a91d-1edf33f68db0" />
<br>
<img width="1158" height="838" alt="image" src="https://github.com/user-attachments/assets/a006cf3c-55a0-4240-b5c0-f71e1861a369" />
<br><br><br>
**실행 목록**
<img width="816" height="634" alt="image" src="https://github.com/user-attachments/assets/7e949ff1-9c15-4f7b-ae70-50e58843163b" />
<br><br><br>
**인사이트 통계**
<img width="1224" height="490" alt="image" src="https://github.com/user-attachments/assets/f4226ac0-34c6-4816-bc40-392166ae4fca" />
<br><br>

## API 명세서
모든 API는 /api 아래에 있으며, 로그인 API를 제외하면 세션 쿠키(aid_session)가 필요합니다. 세션이 없거나 만료되면 401.

### 상태 코드
| 코드 | 의미 |
| --- | --- |
| 404 |	접근할 수 없는 리소스 (다른 사용자의 데이터 포함, 존재 여부를 노출하지 않음) |
| 403 | 권한 부족 (직원의 마스터 전용 기능 호출 등) |
| 409 | 현재 상태에서 처리할 수 없는 요청 (이미 추가됨, 이미 효과 선택됨 등) |
| 422 | 입력값 또는 요청 형식 오류 (한국어 상세 메시지 반환) |
| 429 | 로그인 시도 제한 / 사용 한도 초과 |
| 502 | AI 답변 생성 실패 (데이터를 저장하지 않음) |

### 인증
| 메서드 | 경로 |	설명 | 응답 |
| --- | --- | --- | --- |
| POST | /api/auth/login | 아이디·비밀번호 로그인 및 세션 쿠키 발급 |	204 / 401 / 429 |
| POST | /api/auth/logout | 현재 기기의 세션 삭제	204 |
| GET | /api/auth/me | 로그인 사용자 이름·역할 조회	200 / 401 |
| PUT |	/api/auth/password | 본인 비밀번호 변경 및 다른 기기 세션 삭제 204 / 422 |

### 채팅
| 메서드 | 경로 |	설명 | 응답 |
| --- | --- | --- | --- |
| GET |	/api/messages |	내 대화 목록 조회 (메시지별 진단·보고서 카드 포함) | 200
| POST | /api/messages | 질문 전송 및 답변 생성·저장 | 201 / 422 / 429 / 502
| DELETE | /api/messages | 내 대화 내역 전체 삭제(진단·통계는 유지) | 204

### 보고서
| 메서드 | 경로 |	설명 | 응답 |
| --- | --- | --- | --- |
| POST | /api/reports | Excel·PDF 업로드 (multipart, 5MB 제한) 및 분석 카드 생성·저장 |	201 / 422 / 429 / 502 |

### 실행 목록 · 피드백
| 메서드 | 경로 |	설명 | 응답 |
| --- | --- | --- | --- |
| GET	| /api/diagnoses?feedback=pending&done | 실행 목록 조회 (효과 확인 전 / 완료 상태 필터 지원)	| 200 |
| POST | /api/diagnoses/{id}/record	| 실행 목록에 추가 (진단받은 본인만 가능)	| 204 / 404 / 409 |
| DELETE | /api/diagnoses/{id}/record | 실행 목록에서 삭제 | 204 / 404 / 409 |
| POST | /api/diagnoses/{id}/feedback | 효과 있음/없음 선택 | 201 / 404 / 409 / 422 |
| DELETE | /api/diagnoses/{id}/feedback |	효과 피드백 되돌리기 (마스터 전용) |	204 / 403 / 404 |

### 인사이트 통계
| 메서드 | 경로 |	설명 | 응답 |
| --- | --- | --- | --- |
| GET |	/api/insights |	패턴별 효과 집계 | 200

### 계정 관리 (마스터 전용)
| 메서드 | 경로 |	설명 | 응답 |
| --- | --- | --- | --- |
| GET |	/api/admin/users | 전체 계정 목록 조회 | 200 / 403 |
| POST | /api/admin/users | 직원 계정 추가 | 201 / 403 / 409 / 422 |
| DELETE | /api/admin/users/{id}/active | 직원 비활성화 및 모든 기기에서 세션 삭제 | 204 / 403 / 404 / 409 |
| POST | /api/admin/users/{id}/active | 직원 재활성화 | 204 / 403 / 404 / 409 |
<br><br>

## ERD
<img width="821" height="788" alt="image" src="https://github.com/user-attachments/assets/993879a3-72fd-493e-acc5-fb8180b2afba" />

**대화 내역 삭제** messages만 삭제하고 diagnoses.message_id는 SET NULL 처리하고 실행 목록과 인사이트 통계는 유지
**직원 삭제** 실제 삭제 대신 is_active = false로 변경해 해당 직원의 진단 및 통계 데이터를 보존
모든 시간은 UTC(timezone 포함)로 저장
<br><br>

## 배포 및 인프라
| Render | 설정 |
| --- | --- |
| 항목 | 값 |
| 플랜 / 지역 |	Free / Singapore |
| Build Command |	python -m pip install -r requirements.txt && cd frontend && npm ci && npm run build |
| Start Command |	python -m uvicorn aid.server:app --host 0.0.0.0 --port $PORT |
<br><br>

## 환경 변수 (값은 비공개)
|이름	| 용도 |
| --- | --- |
| OPENAI_API_KEY | OpenAI API 호출 |
| PATTERN_KEY	| 암호화된 패턴표 복호화 키 |
| DATABASE_URL | PostgreSQL 접속 주소(production / dev 분리) |
| ENABLE_DOCS | true일 때만 Swagger(/docs) 활성화(배포 환경에서는 미설정) |
| PYTHON_VERSION, NODE_VERSION | Render 빌드 런타임 버전 |

패턴표는 암호화된 상태로 저장되며 복호화키 없이는 서버가 시작되지 않습니다. 따라서 외부 사용자의 로컬 실행은 지원하지 않습니다.
<br><br>

## 무료 플랜 제약과 대응
| 제약 | 대응 |
| --- | --- |
| Render 15분 미사용 시 잠듦, RAM 512MB | 엑셀 read_only 읽기, 파일 5MB·시트/행/열·PDF 쪽수 상한 |
| Neon 5분 미사용 시 잠듦	| pool_pre_ping으로 끊긴 연결 자동 확인 |
| Cloudflare 요청 시간 제한(약 100초) |	보고서 분석 1회 약 15~50초로 측정·관리 |
<br><br>

## 프로젝트 구조
<img width="853" height="693" alt="image" src="https://github.com/user-attachments/assets/c4e9e56e-9367-4051-8a70-6d67ea720fc4" />
<br><br>

## 테스트
python -m pytest
<br>
- 557개 테스트, DB는 SQLite in-memory, OpenAI 호출은 가짜 응답으로 대체
- 실제 보고서 샘플은 저장소에 올리지 않고, 테스트에서 비슷한 구조의 엑셀·PDF를 코드로 생성
- 실제 GPT 결과는 수동 확인 스크립트(aid/scripts/try_report.py)와 시나리오 테스트로 확인
<br><br>

## 개발 기록 (블로그)
https://hanjsnote.tistory.com/

## 이 프로젝트는 광고 회사 울프웍스(https://www.wfws.co.kr/)의 의뢰를 받아 제작한 시연용 프로젝트 입니다.
