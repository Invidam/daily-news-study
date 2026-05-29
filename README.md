# daily-news-study

NYT 뉴스를 자동으로 수집·분석해 텔레그램으로 영어 학습 자료를 제공하는 봇.

## 전체 흐름

```
[입력]
  1-A. 텔레그램에 URL 전송         → 기사 자동 크롤링
  1-B. 텔레그램에 텍스트 붙여넣기  → 직접 분석
  1-C. RSS 자동 수집 (1시간 간격)  → NYT /briefing/ 기사 자동 감지

[처리 — Gemini 2.5 Flash]
  · 한국어 3줄 요약
  · 핵심 단어 5개 (뜻 + 예문)
  · 주요 문법/구문 2~3개 (포인트 + 설명 + 예문)

[출력]
  · 텔레그램 봇으로 전송 (요약, 단어, 문법, 링크)
  · 터미널 동시 출력
  · SQLite DB 저장 (study.db)
  · 로그 파일 저장 (app-log/)

[학습]
  · /review로 하루 전/일주일 전/한달 전 내용 복습
  · /quiz로 기간별 객관식 단어 퀴즈 (정답 결과 DB 저장)
  · /stats로 퀴즈 정답률 통계 조회
```

## 명령어

| 명령어 | 설명 |
|--------|------|
| URL 전송 | 기사 크롤링 후 분석 결과 전송 |
| 텍스트 전송 | 본문 직접 붙여넣어 분석 |
| `/list` | 최근 5개 학습 기록 조회 |
| `/random` | DB에서 랜덤 단어 (스포일러 형식) |
| `/quiz 1d` | 오늘 학습한 단어로 객관식 퀴즈 |
| `/quiz 1w` | 최근 1주 학습한 단어로 객관식 퀴즈 |
| `/quiz 1m` | 최근 1달 학습한 단어로 객관식 퀴즈 |
| `/stats` | 오늘 / 최근 7일 / 전체 퀴즈 정답률 |
| `/review 1day` | 하루 전 학습 내용 복습 |
| `/review 1week` | 일주일 전 학습 내용 복습 |
| `/review 1month` | 한달 전 학습 내용 복습 |
| `/help` | 사용법 안내 |

## 일반 사용 흐름

```
1. 뉴스 보기
   → URL 또는 텍스트 전송 → Gemini 분석 결과 수신

2. 퀴즈로 복습
   → /quiz 1d  (오늘 뉴스 단어)
   → /quiz 1w  (1주 전 뉴스 단어)
   → /quiz 1m  (1달 전 뉴스 단어)
   버튼 클릭 → 정답/오답 피드백 + DB 저장

3. 성과 확인
   → /stats → 오늘 / 7일 / 전체 정답률 확인
```

## 파일 구조

```
daily-news-study/
├── main.py          # 텔레그램 봇 엔트리포인트
├── analyzer.py      # Gemini API 분석 (gemini-2.5-flash)
├── crawler.py       # URL → 기사 본문 추출
├── db.py            # SQLite CRUD
├── rss_fetcher.py   # NYT RSS 자동 수집
├── logger.py        # 공통 로거 (app-log/ 저장)
├── app-log/         # 모듈별 로그 파일 (자동 생성)
├── study.db         # 학습 DB (자동 생성, gitignore)
└── tests/           # pytest 테스트
```

## DB 구조

| 테이블 | 용도 |
|--------|------|
| `learning_logs` | 기사별 분석 결과 (요약, 단어, 문법) |
| `review_sessions` | 복습/퀴즈 세션 기록 |
| `review_results` | 퀴즈 정답/오답 기록 (날짜별 성공률 집계 기반) |

## 설치 및 실행

```bash
# 1. 패키지 설치
python -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. 환경 변수 설정
cp .env.example .env
# .env 파일에 API 키 입력

# 3. 봇 실행
.venv/bin/python main.py

# 4. 테스트
.venv/bin/python -m pytest tests/ -v
```

## 환경 변수 (.env)

| 변수 | 설명 |
|------|------|
| `TELEGRAM_TOKEN` | BotFather에서 발급한 봇 토큰 |
| `GEMINI_API_KEY` | Google AI Studio에서 발급한 키 (gemini-2.5-flash 지원 필요) |
| `NOTIFY_CHAT_ID` | RSS 새 기사 알림 받을 텔레그램 채팅 ID |

## 주의사항

- NYT는 페이월로 본문 크롤링이 제한될 수 있음 → 실패 시 RSS summary로 자동 fallback
- Gemini API free tier는 일부 계정에서 `limit: 0` 오류 발생 → gemini-2.5-flash 사용 권장
- `study.db` 삭제 시 모든 학습 기록 초기화됨# daily-news-study
