#!/bin/bash
# 로컬 수동 테스트 스크립트 (통합)
# claude -p 호출이 포함되어 있으므로 별도 터미널에서 실행하세요.
#
# 사용법:
#   chmod +x test_local.sh
#   ./test_local.sh              # 전체 테스트 (기본 텍스트 사용)
#   ./test_local.sh ex.txt       # 파일에서 텍스트 읽어서 분석
#   ./test_local.sh <url>        # URL 크롤링 + 분석

set -e

VENV=".venv/bin/python"
ARG="${1:-}"
DIVIDER="======================================================="

echo "$DIVIDER"
echo " 로컬 수동 테스트"
echo "$DIVIDER"

# ── 1. claude -p 기본 동작 확인 ──────────────────────────────────────────────
echo ""
echo "[1] claude -p 기본 동작 확인..."
RESULT=$(echo "Say hello in Korean in one sentence." | claude -p --model sonnet --output-format json 2>&1)
if [ $? -eq 0 ]; then
    echo "    OK: $RESULT"
else
    echo "    FAIL: claude -p 실행 불가"
    echo "    $RESULT"
    exit 1
fi

# ── 2. 분석 테스트 (모드 자동 선택) ──────────────────────────────────────────
echo ""
if [ -f "$ARG" ]; then
    # 파일 입력 모드
    CHAR_COUNT=$(wc -m < "$ARG" | tr -d ' ')
    echo "[2] 텍스트 파일 분석: $ARG ($CHAR_COUNT자)"
    MODE="file"
elif echo "$ARG" | grep -qE '^https?://'; then
    echo "[2] URL 분석: $ARG"
    MODE="url"
else
    echo "[2] 기본 텍스트 분석..."
    MODE="default"
fi

$VENV -c "
from dotenv import load_dotenv; load_dotenv()
import sys, json, db, analyzer
from crawler import fetch_article_text, is_valid_url

db.init_db()

mode = '$MODE'
arg = '''$ARG'''

FALLBACK_TEXT = '''The Federal Reserve held interest rates steady on Wednesday, signaling that
policymakers remain cautious about cutting borrowing costs too quickly amid
stubborn inflation. The decision was widely anticipated by markets, but the
accompanying statement and projections offered fresh clues about the central
bank thinking on the path forward for monetary policy.'''

source_url = None

if mode == 'file':
    with open(arg, 'r') as f:
        text = f.read().strip()
    if len(text) < 200:
        print(f'    ERROR: {len(text)}자 — 200자 미만, 분석 불가')
        sys.exit(1)
    print(f'    입력: {len(text)}자')
elif mode == 'url':
    source_url = arg
    print(f'    URL 유효성: {is_valid_url(arg)}')
    try:
        text = fetch_article_text(arg)
        print(f'    크롤링 성공: {len(text)}자')
    except ValueError as e:
        print(f'    크롤링 실패: {e}')
        print('    fallback 텍스트 사용')
        text = FALLBACK_TEXT
else:
    text = FALLBACK_TEXT
    print(f'    fallback 텍스트 사용: {len(text)}자')

print()
print('    분석 중...')
result = analyzer.analyze(text)

if result.get('error'):
    print(f'    FAIL: {result[\"error\"]}')
    sys.exit(1)

print('    OK')
print()
print('━' * 55)
print('📝 요약')
print(result['summary'])

print()
print('📚 핵심 단어')
for v in result['vocab']:
    print(f'  • {v[\"word\"]} — {v[\"meaning\"]}')
    print(f'    {v[\"example\"]}')

print()
print('🔍 문법/구문')
for g in result['grammar']:
    print(f'  • {g[\"point\"]}')
    print(f'    {g[\"explanation\"]}')
    print(f'    예문: {g[\"example\"]}')
print('━' * 55)

# DB 저장
print()
print('[3] DB 저장...')
log_id = db.insert_log(
    original_text=text,
    summary=result['summary'],
    vocab=result['vocab'],
    grammar=result['grammar'],
    source_url=source_url,
)
print(f'    저장 완료 (ID: {log_id})')

# 최근 기록 조회
print()
print('[4] 최근 기록 조회...')
logs = db.get_recent_logs(1)
print(f'    ID={logs[0][\"id\"]}, 요약: {logs[0][\"summary\"][:40]}...')

# 랜덤 단어
print()
print('[5] 랜덤 단어...')
word = db.get_random_vocab()
print(f'    {word[\"word\"]} — {word[\"meaning\"]}')

# 복습 세션
print()
print('[6] 복습 세션 생성/완료...')
session_id = db.create_review_session('1day', [log_id])
db.finish_review_session(session_id)
session = db.get_review_session(session_id)
print(f'    session_id={session_id}, type={session[\"session_type\"]}, finished={session[\"finished_at\"][:19]}')

print()
print('✅ 전체 테스트 완료!')
"

echo ""
echo "$DIVIDER"
echo " 모든 로컬 테스트 완료"
echo "$DIVIDER"
