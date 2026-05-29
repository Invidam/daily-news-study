# AGENT.md — AI 에이전트 가이드

## 프로젝트 개요

NYT 뉴스레터 학습 봇. 텔레그램 봇 + Claude CLI (`claude -p`) + SQLite로 구성된 로컬 실행 시스템.

## 핵심 파일

| 파일 | 역할 |
|------|------|
| `main.py` | 텔레그램 봇 엔트리포인트. RSS polling 스레드도 여기서 시작 |
| `analyzer.py` | Claude CLI 호출 (`claude -p --model sonnet --output-format json`). `analyze()`, `analyze_from_url()` |
| `crawler.py` | URL → 기사 본문 추출 (BeautifulSoup). 페이월 시 ValueError |
| `db.py` | SQLite CRUD. DB 파일: `study.db` (gitignore) |
| `rss_fetcher.py` | NYT RSS 수집. `/briefing/` URL 또는 키워드로 필터링 |
| `logger.py` | 공통 로거 팩토리. `app-log/` 에 일별 rotate 저장 |
| `tests/` | pytest 테스트. 모든 외부 API는 mock 처리 |

## 개발 규칙

### 테스트
- 모든 모듈에 대응하는 테스트 파일 존재 (`test_*.py`)
- Claude CLI, 텔레그램 API, RSS 피드는 반드시 mock 처리
- DB 테스트는 `tmp_path` fixture로 임시 파일 사용
- 코드 수정 후 반드시 `pytest tests/ -v` 실행
- **로컬 수동 테스트**: `claude -p` 호출이 포함된 테스트는 Claude Code 세션 내에서 실행 불가 → 별도 터미널에서 `./test_local.sh` 실행

### DB 스키마
- 테이블: `learning_logs`, `review_sessions`, `review_results`
- `init_db()`는 `CREATE TABLE IF NOT EXISTS` 사용 → `study.db` 삭제 없이 새 실행 가능
- grammar 컬럼: JSON 배열(`list[dict]`) 또는 문자열(구버전) 둘 다 저장 가능. 읽을 때 `json.loads()` 시도 후 실패 시 문자열로 처리

### 로깅
- 모든 모듈: `from logger import get_logger; logger = get_logger(__name__)` 패턴
- 로그 저장: `app-log/{모듈명}.log` (일별 rotate, 30일 보관)
- 터미널: INFO 이상, 파일: DEBUG 이상

### AI 모델
- 현재: Claude CLI (`claude -p --model sonnet --output-format json`)
- 시스템 프롬프트와 유저 프롬프트 분리 (`--system-prompt` 옵션)
- `--output-format json`으로 JSON 응답 강제
- (이전) Gemini API → Claude CLI로 마이그레이션 완료

### 학습 난이도
- 현재: 상급 (B2~C1, 수능/TOEFL level)
- 요약: 5~7문장, 예문은 기사에서 직접 발췌

### 단어(vocab) 분석
- **단락별 분석**: 기사를 단락(paragraph) 단위로 나눠 각 단락당 최대 5개 핵심 단어 제공
- 모델: opus
- DB 저장 구조: `[{"paragraph": 1, "words": [{word, meaning, example}, ...]}, ...]`
- 기존 flat 구조(`[{word, meaning, example}]`)와 하위 호환: `db._flatten_vocab()`로 flat list 변환
- 퀴즈/복습 등 기존 기능은 `_flatten_vocab()`을 통해 정상 동작

### RSS 필터링
- `rss_fetcher.py`의 `fetch_articles()`는 `/briefing/` URL 또는 KEYWORDS 제목으로 필터링
- feedparser가 NYT RSS를 직접 파싱 못함 → `requests`로 먼저 받아서 `feedparser.parse(content)` 사용

### 환경 변수
- `.env` 파일 필수: `TELEGRAM_TOKEN`, `NOTIFY_CHAT_ID`
- Claude CLI 인증은 `claude` 자체 설정 사용 (별도 API 키 불필요)
- `.env`는 gitignore — 절대 커밋하지 않음

## 실행

```bash
# 단위 테스트 (mock, Claude Code 세션 내에서 실행 가능)
.venv/bin/python -m pytest tests/ -v

# 봇 실행
.venv/bin/python main.py

# 로컬 수동 테스트 (실제 claude -p 호출, 별도 터미널에서 실행)
./test_local.sh              # 기본 텍스트로 전체 테스트
./test_local.sh ex.txt       # 파일 입력 분석 (PressReader 등 크롤링 불가 기사)
./test_local.sh https://...  # URL 크롤링 + 분석
```

## 텍스트 직접 입력

- 텔레그램에서 200자 이상의 텍스트를 직접 붙여넣으면 `analyzer.analyze()`로 분석
- PressReader 등 JS 렌더링 사이트처럼 크롤링 불가한 기사에 활용
- URL 입력과 자동 구분 (URL이면 크롤링, 아니면 텍스트 분석)

## 구현 단계 (PLAN.md 참고)

- Phase 1: 기본 봇 ✅
- Phase 2: RSS 자동 수집 ✅
- Phase 3: 파이프라인 재설계 ✅
- Phase 4: 퀴즈 기능 ✅
- Phase 5: 텍스트 직접 입력 분석 ✅

## Retry (재분석)

- `/retry [id]` — 분석 실패한 기사를 재분석
  - ID 지정 시: 해당 기록 1건만 재분석
  - ID 생략 시: summary가 NULL이고 source_url이 있는 실패 기록 전부 재분석
- 재분석 성공 시 기존 DB 기록을 업데이트 (`db.update_log_analysis()`) — 새 row 생성 안 함
- 관련 DB 함수: `get_failed_logs()`, `update_log_analysis()`

## 퀴즈 기능

- `/quiz <1d|1w|1m>` — 기간별 단어 4지선다 InlineKeyboard 퀴즈
- `/stats` — 오늘/7일/전체 정답률 조회
- 퀴즈 결과는 `review_results` 테이블에 저장 (`session_id` nullable)
- 진행 중인 퀴즈 상태는 `main._quiz_state` dict (메모리, chat_id 키)
- 관련 DB 함수: `get_vocab_by_period()`, `get_all_vocab()`, `get_quiz_stats()`
