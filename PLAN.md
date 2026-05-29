# NYT 뉴스레터 학습 봇 — 구현 계획 및 진행 현황

## 개요
NYT The Morning 뉴스레터를 Gemini API로 분석(요약/단어/구문)하고,
텔레그램 봇으로 결과를 수신·퀴즈·복습하는 로컬 실행 학습 도우미.
도메인/서버 불필요, 노트북에서 polling 방식으로 동작.

---

## 아키텍처

```
[뉴스 소스]           [처리]                  [저장/전달]
텔레그램 입력   →   analyzer.py (Gemini)  →  SQLite (study.db)
RSS 자동수집   →   crawler.py (본문추출)  →  텔레그램 봇 응답
```

### 파일 구조
```
daily-news-study/
├── .env                  # TELEGRAM_TOKEN, GEMINI_API_KEY (gitignore)
├── .env.example          # 키 템플릿
├── .gitignore
├── requirements.txt
├── PLAN.md               # 이 파일
├── AGENT.md              # AI 에이전트 가이드
├── README.md             # 사용자 문서
├── main.py               # 텔레그램 봇 엔트리포인트
├── db.py                 # SQLite CRUD
├── analyzer.py           # Gemini API 분석
├── crawler.py            # URL → 기사 본문 추출
├── rss_fetcher.py        # NYT RSS 자동 수집
├── logger.py             # 공통 로거
└── tests/
    ├── test_db.py
    ├── test_analyzer.py
    ├── test_crawler.py
    ├── test_logger.py
    ├── test_rss_fetcher.py
    └── test_quiz.py
```

---

## 단계별 계획

### ✅ Phase 1: 기본 봇 구현 (완료)

**목표:** 텍스트를 텔레그램으로 전송 → Gemini 분석 → SQLite 저장 → 결과 회신

- [x] `.gitignore`, `.env.example`, `requirements.txt` 세팅
- [x] `db.py` — SQLite CRUD
- [x] `analyzer.py` — Gemini Flash 분석 (요약/단어5개/문법), JSON 파싱, 에러 처리
- [x] `main.py` — 텔레그램 봇 (`/start`, `/help`, `/list`, `/random`, 텍스트 핸들러)
- [x] 테스트 작성 및 통과

---

### ✅ Phase 2: RSS 자동 수집 (완료)

**목표:** 폰에서 직접 복붙하지 않아도 NYT RSS에서 자동으로 기사를 수집해 분석

- [x] `rss_fetcher.py` — NYT RSS polling, Morning Briefing 필터링, 중복 방지
- [x] `db.py` — `source_url` 컬럼, `is_url_saved()` 추가
- [x] `main.py` — 백그라운드 스레드로 1시간 간격 polling, RSS 알림 전송
- [x] 테스트 작성 및 통과

---

### ✅ Phase 3: 구조 재설계 (완료)

**목표:** 입력→처리→출력→학습 파이프라인 완성

- [x] `logger.py` — 공통 로깅 팩토리 (터미널 + `app-log/` 파일 저장, 일별 rotate)
- [x] `crawler.py` — URL → 기사 본문 추출 (BeautifulSoup)
- [x] `analyzer.py` — `analyze_from_url()` 추가, grammar JSON 배열 구조
- [x] `db.py` — `review_sessions`, `review_results` 테이블, 복습 CRUD 추가
- [x] `main.py` — URL 핸들러, `/review` 명령어 추가
- [x] 테스트 37/37 통과

---

### ✅ Phase 4: 퀴즈 기능 (완료)

**목표:** 텔레그램에서 직접 객관식 퀴즈를 풀고 결과를 DB에 저장·조회

- [x] `db.py`
  - `get_all_vocab()` — 전체 단어 목록 (오답 보기 생성용)
  - `get_vocab_by_period(period)` — 기간별(`1d`/`1w`/`1m`) 단어 조회
  - `get_quiz_stats()` — 오늘/7일/전체 정답률 집계
  - `review_results.session_id` nullable 변경 (퀴즈 단독 저장 지원)
- [x] `main.py`
  - `/quiz <1d|1w|1m>` — 기간별 단어 4지선다 InlineKeyboard 퀴즈
  - 퀴즈 답변 콜백 — 정답/오답 피드백, `review_results` 저장, 세션 완료 처리
  - `/stats` — 날짜별 퀴즈 정답률 조회
- [x] `tests/test_quiz.py` — 16개 테스트 작성 및 통과
- [x] 전체 테스트 53/53 통과

---

### 🔲 Phase 5: 하이브리드 AI 파이프라인 (선택)

**목표:** 단계별 모델 분리로 품질/속도/비용 최적화

| 단계 | 작업 | 모델 | 이유 |
|------|------|------|------|
| 1 | 텍스트 정제 및 섹션 구분 | Flash | 단순 처리, 속도 중요 |
| 2 | 심층 요약 + 구문 분석 | Pro | 문맥 파악 정교함 필요 |
| 3 | 단어 5개 추출 + 한글 뜻 | Flash | 단어 매칭은 Flash로 충분 |
| 4 | 결과 병합 → JSON | Flash | 포맷팅은 가벼운 모델로 |

비용 대비 효과 확인 후 결정.

---

## 현재 진행 상황

| 항목 | 상태 |
|------|------|
| Phase 1 기본 봇 | ✅ 완료 |
| Phase 2 RSS 수집 | ✅ 완료 |
| Phase 3 파이프라인 재설계 | ✅ 완료 |
| Phase 4 퀴즈 기능 | ✅ 완료 (테스트 53/53) |
| Phase 5 하이브리드 AI | 🔲 미시작 (선택) |

---

## 실행 방법

```bash
# 봇 실행
.venv/bin/python main.py

# 테스트
.venv/bin/python -m pytest tests/ -v

# E2E 테스트 (실제 Gemini API 호출)
.venv/bin/python test_e2e.py
```