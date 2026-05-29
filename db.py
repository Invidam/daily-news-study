import json
import random
import sqlite3
from datetime import datetime, timedelta, timezone

from logger import get_logger

logger = get_logger(__name__)

DB_PATH = "study.db"


def get_conn(db_path: str = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str = DB_PATH) -> None:
    logger.debug("DB 초기화: %s", db_path)
    with get_conn(db_path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS learning_logs (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at    TEXT NOT NULL,
                original_text TEXT NOT NULL,
                summary       TEXT,
                vocab         TEXT,
                grammar       TEXT,
                quiz          TEXT,
                reviewed      INTEGER DEFAULT 0,
                source_url    TEXT UNIQUE
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS review_sessions (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                session_type TEXT NOT NULL,
                started_at   TEXT NOT NULL,
                finished_at  TEXT,
                log_ids      TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS review_results (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id   INTEGER REFERENCES review_sessions(id),
                log_id       INTEGER NOT NULL REFERENCES learning_logs(id),
                item_type    TEXT NOT NULL,
                item_index   INTEGER NOT NULL,
                item_content TEXT NOT NULL,
                is_correct   INTEGER NOT NULL,
                answered_at  TEXT NOT NULL
            )
        """)
    logger.info("DB 초기화 완료: %s", db_path)


# ── learning_logs ─────────────────────────────────────────────────────────────

def insert_log(
    original_text: str,
    summary: str | None = None,
    vocab: list | None = None,
    grammar: list | str | None = None,
    quiz: list | None = None,
    source_url: str | None = None,
    db_path: str = DB_PATH,
) -> int:
    created_at = datetime.now(timezone.utc).isoformat()
    vocab_json = json.dumps(vocab, ensure_ascii=False) if vocab is not None else None
    quiz_json = json.dumps(quiz, ensure_ascii=False) if quiz is not None else None
    grammar_val = (
        json.dumps(grammar, ensure_ascii=False) if isinstance(grammar, list) else grammar
    )

    with get_conn(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO learning_logs
                (created_at, original_text, summary, vocab, grammar, quiz, source_url)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (created_at, original_text, summary, vocab_json, grammar_val, quiz_json, source_url),
        )
        log_id = cursor.lastrowid
    logger.info("학습 기록 저장: id=%d url=%s", log_id, source_url or "-")
    return log_id


def is_url_saved(url: str, db_path: str = DB_PATH) -> bool:
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT id FROM learning_logs WHERE source_url = ?", (url,)
        ).fetchone()
    return row is not None


def get_recent_logs(n: int = 5, db_path: str = DB_PATH) -> list[dict]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM learning_logs ORDER BY created_at DESC LIMIT ?", (n,)
        ).fetchall()
    return [dict(r) for r in rows]


def _flatten_vocab(vocab_data: list) -> list[dict]:
    """단락별 vocab 구조와 기존 flat 구조 모두 flat list로 변환.

    새 구조: [{"paragraph": 1, "words": [{word, meaning, example}, ...]}, ...]
    기존 구조: [{word, meaning, example}, ...]
    """
    if not vocab_data:
        return []
    # 새 구조: paragraph/words 키가 있는 경우
    if isinstance(vocab_data[0], dict) and "words" in vocab_data[0]:
        flat = []
        for para in vocab_data:
            flat.extend(para.get("words", []))
        return flat
    # 기존 flat 구조
    return vocab_data


def get_random_vocab(db_path: str = DB_PATH) -> dict | None:
    """vocab이 있는 기록 중 랜덤으로 단어 1개 반환."""
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT id, vocab FROM learning_logs WHERE vocab IS NOT NULL ORDER BY RANDOM() LIMIT 1"
        ).fetchone()
    if not row:
        return None
    vocab_list = _flatten_vocab(json.loads(row["vocab"]))
    if not vocab_list:
        return None
    word = random.choice(vocab_list)
    word["log_id"] = row["id"]
    return word


def get_all_vocab(db_path: str = DB_PATH) -> list[dict]:
    """저장된 모든 단어 목록 반환 (퀴즈 오답 생성용)."""
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT id, vocab FROM learning_logs WHERE vocab IS NOT NULL"
        ).fetchall()
    result = []
    for row in rows:
        vocab_list = _flatten_vocab(json.loads(row["vocab"]))
        for word in vocab_list:
            word["log_id"] = row["id"]
            result.append(word)
    return result


def get_vocab_by_period(
    period: str,  # '1d' | '1w' | '1m'
    db_path: str = DB_PATH,
) -> list[dict]:
    """기간 내 학습 기록의 단어 목록 반환. period가 None이면 전체 반환."""
    delta = {"1d": 1, "1w": 7, "1m": 30}.get(period)
    if delta is None:
        raise ValueError(f"period는 '1d' | '1w' | '1m' 중 하나여야 합니다: {period}")

    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=delta)).isoformat()

    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT id, vocab FROM learning_logs WHERE vocab IS NOT NULL AND created_at >= ?",
            (since,),
        ).fetchall()
    result = []
    for row in rows:
        vocab_list = _flatten_vocab(json.loads(row["vocab"]))
        for word in vocab_list:
            word["log_id"] = row["id"]
            result.append(word)
    return result


def get_today_logs(db_path: str = DB_PATH) -> list[dict]:
    """오늘(자정 이후) 학습 기록 반환."""
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM learning_logs WHERE created_at >= ? ORDER BY created_at",
            (today_start,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_vocab_today(db_path: str = DB_PATH) -> list[dict]:
    """오늘 학습 기록의 단어 목록 반환."""
    result = []
    for log in get_today_logs(db_path):
        if not log.get("vocab"):
            continue
        for word in _flatten_vocab(json.loads(log["vocab"])):
            word["log_id"] = log["id"]
            result.append(word)
    return result


def get_quiz_stats(db_path: str = DB_PATH) -> dict:
    """퀴즈 정답률 통계 반환.

    Returns:
        {
            "today": {"total": int, "correct": int},
            "week":  {"total": int, "correct": int},
            "all":   {"total": int, "correct": int},
        }
    """
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    week_start = (now - timedelta(days=7)).isoformat()

    with get_conn(db_path) as conn:
        def _fetch(since: str | None) -> tuple[int, int]:
            if since:
                row = conn.execute(
                    "SELECT COUNT(*) as total, SUM(is_correct) as correct "
                    "FROM review_results WHERE answered_at >= ?",
                    (since,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) as total, SUM(is_correct) as correct FROM review_results"
                ).fetchone()
            total = row["total"] or 0
            correct = int(row["correct"] or 0)
            return total, correct

        today_total, today_correct = _fetch(today_start)
        week_total, week_correct = _fetch(week_start)
        all_total, all_correct = _fetch(None)

    return {
        "today": {"total": today_total, "correct": today_correct},
        "week":  {"total": week_total,  "correct": week_correct},
        "all":   {"total": all_total,   "correct": all_correct},
    }


def get_log_by_id(log_id: int, db_path: str = DB_PATH) -> dict | None:
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM learning_logs WHERE id = ?", (log_id,)
        ).fetchone()
    return dict(row) if row else None


def get_failed_logs(db_path: str = DB_PATH) -> list[dict]:
    """분석 실패한(summary가 NULL인) 기록 중 source_url이 있는 것만 반환."""
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM learning_logs WHERE summary IS NULL AND source_url IS NOT NULL "
            "ORDER BY created_at DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def update_log_analysis(
    log_id: int,
    summary: str | None,
    vocab: list | None,
    grammar: list | None,
    db_path: str = DB_PATH,
) -> None:
    """분석 결과를 기존 기록에 업데이트."""
    vocab_json = json.dumps(vocab, ensure_ascii=False) if vocab is not None else None
    grammar_json = json.dumps(grammar, ensure_ascii=False) if grammar is not None else None
    with get_conn(db_path) as conn:
        conn.execute(
            "UPDATE learning_logs SET summary = ?, vocab = ?, grammar = ? WHERE id = ?",
            (summary, vocab_json, grammar_json, log_id),
        )
    logger.info("학습 기록 업데이트: id=%d", log_id)


def mark_reviewed(log_id: int, db_path: str = DB_PATH) -> None:
    with get_conn(db_path) as conn:
        conn.execute("UPDATE learning_logs SET reviewed = 1 WHERE id = ?", (log_id,))
    logger.debug("reviewed 표시: log_id=%d", log_id)


def get_logs_for_review(
    session_type: str,  # '1day' | '1week' | '1month'
    db_path: str = DB_PATH,
) -> list[dict]:
    """session_type에 따라 1일/7일/30일 전 ±12h window의 학습 기록 반환."""
    delta = {"1day": 1, "1week": 7, "1month": 30}.get(session_type)
    if delta is None:
        raise ValueError(f"session_type은 '1day' | '1week' | '1month' 중 하나여야 합니다: {session_type}")

    now = datetime.now(timezone.utc)
    center = now - timedelta(days=delta)
    start = (center - timedelta(hours=12)).isoformat()
    end = (center + timedelta(hours=12)).isoformat()

    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM learning_logs WHERE created_at BETWEEN ? AND ? ORDER BY created_at",
            (start, end),
        ).fetchall()
    logger.debug("복습 대상 조회: type=%s, 기간=%s~%s, 결과=%d건", session_type, start, end, len(rows))
    return [dict(r) for r in rows]


# ── review_sessions / review_results ─────────────────────────────────────────

def create_review_session(
    session_type: str,
    log_ids: list[int],
    db_path: str = DB_PATH,
) -> int:
    started_at = datetime.now(timezone.utc).isoformat()
    with get_conn(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO review_sessions (session_type, started_at, log_ids) VALUES (?, ?, ?)",
            (session_type, started_at, json.dumps(log_ids)),
        )
        session_id = cursor.lastrowid
    logger.info("복습 세션 생성: id=%d type=%s logs=%s", session_id, session_type, log_ids)
    return session_id


def finish_review_session(session_id: int, db_path: str = DB_PATH) -> None:
    finished_at = datetime.now(timezone.utc).isoformat()
    with get_conn(db_path) as conn:
        conn.execute(
            "UPDATE review_sessions SET finished_at = ? WHERE id = ?",
            (finished_at, session_id),
        )
    logger.info("복습 세션 완료: id=%d", session_id)


def insert_review_result(
    log_id: int,
    item_type: str,   # 'vocab' | 'grammar'
    item_index: int,
    item_content: dict,
    is_correct: bool,
    session_id: int | None = None,
    db_path: str = DB_PATH,
) -> int:
    answered_at = datetime.now(timezone.utc).isoformat()
    with get_conn(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO review_results
                (session_id, log_id, item_type, item_index, item_content, is_correct, answered_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (session_id, log_id, item_type, item_index,
             json.dumps(item_content, ensure_ascii=False), int(is_correct), answered_at),
        )
        result_id = cursor.lastrowid
    logger.debug("복습 결과 저장: session=%s log=%d type=%s correct=%s",
                 session_id, log_id, item_type, is_correct)
    return result_id


def get_review_session(session_id: int, db_path: str = DB_PATH) -> dict | None:
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM review_sessions WHERE id = ?", (session_id,)
        ).fetchone()
    return dict(row) if row else None


def get_wrong_review_items(
    session_type: str | None = None,
    db_path: str = DB_PATH,
) -> list[dict]:
    """틀린 복습 항목 목록. session_type으로 필터링 가능."""
    with get_conn(db_path) as conn:
        if session_type:
            rows = conn.execute(
                """
                SELECT rr.* FROM review_results rr
                JOIN review_sessions rs ON rr.session_id = rs.id
                WHERE rr.is_correct = 0 AND rs.session_type = ?
                ORDER BY rr.answered_at DESC
                """,
                (session_type,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM review_results WHERE is_correct = 0 ORDER BY answered_at DESC"
            ).fetchall()
    return [dict(r) for r in rows]
