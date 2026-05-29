import json
from datetime import datetime, timedelta, timezone

import pytest

import db


@pytest.fixture
def tmp_db(tmp_path):
    path = str(tmp_path / "test.db")
    db.init_db(path)
    return path


# ── 기존 테스트 ──────────────────────────────────────────────────────────────

def test_init_db_creates_all_tables(tmp_db):
    conn = db.get_conn(tmp_db)
    tables = {t["name"] for t in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()}
    assert "learning_logs" in tables
    assert "review_sessions" in tables
    assert "review_results" in tables


def test_insert_and_get_log(tmp_db):
    vocab = [{"word": "ephemeral", "meaning": "덧없는", "example": "Life is ephemeral."}]
    grammar = [{"point": "so~that", "explanation": "결과절", "example": "So hot that..."}]

    log_id = db.insert_log(
        original_text="Test article text",
        summary="요약 테스트",
        vocab=vocab,
        grammar=grammar,
        db_path=tmp_db,
    )
    assert log_id == 1

    log = db.get_log_by_id(log_id, db_path=tmp_db)
    assert log["original_text"] == "Test article text"
    assert log["summary"] == "요약 테스트"
    assert json.loads(log["vocab"]) == vocab
    assert json.loads(log["grammar"]) == grammar
    assert log["reviewed"] == 0


def test_insert_log_grammar_string(tmp_db):
    """기존 문자열 grammar도 저장 가능해야 함 (하위 호환)."""
    log_id = db.insert_log(
        original_text="text", grammar="old string grammar", db_path=tmp_db
    )
    log = db.get_log_by_id(log_id, db_path=tmp_db)
    assert log["grammar"] == "old string grammar"


def test_get_recent_logs(tmp_db):
    for i in range(7):
        db.insert_log(original_text=f"Article {i}", db_path=tmp_db)

    logs = db.get_recent_logs(5, db_path=tmp_db)
    assert len(logs) == 5
    assert logs[0]["original_text"] == "Article 6"


def test_mark_reviewed(tmp_db):
    log_id = db.insert_log(original_text="Some text", db_path=tmp_db)
    db.mark_reviewed(log_id, db_path=tmp_db)
    log = db.get_log_by_id(log_id, db_path=tmp_db)
    assert log["reviewed"] == 1


def test_get_random_vocab_returns_word(tmp_db):
    vocab = [
        {"word": "resilient", "meaning": "회복력 있는", "example": "She is resilient."},
        {"word": "pivotal", "meaning": "중요한", "example": "A pivotal moment."},
    ]
    db.insert_log(original_text="text", vocab=vocab, db_path=tmp_db)

    result = db.get_random_vocab(db_path=tmp_db)
    assert result is not None
    assert result["word"] in ["resilient", "pivotal"]
    assert "log_id" in result


def test_get_random_vocab_paragraph_structure(tmp_db):
    """단락별 vocab 구조에서도 단어가 정상 반환되는지 확인."""
    vocab = [
        {
            "paragraph": 1,
            "words": [
                {"word": "upended", "meaning": "뒤집다", "example": "He upended negotiations."},
                {"word": "bucking", "meaning": "거스르다", "example": "Bucking the trend."},
            ]
        },
        {
            "paragraph": 2,
            "words": [
                {"word": "nascent", "meaning": "초기의", "example": "A nascent effort."},
            ]
        }
    ]
    db.insert_log(original_text="text", vocab=vocab, db_path=tmp_db)

    result = db.get_random_vocab(db_path=tmp_db)
    assert result is not None
    assert result["word"] in ["upended", "bucking", "nascent"]
    assert "log_id" in result


def test_get_all_vocab_paragraph_structure(tmp_db):
    """단락별 vocab 구조에서 get_all_vocab이 flat list를 반환하는지 확인."""
    vocab = [
        {"paragraph": 1, "words": [
            {"word": "upended", "meaning": "뒤집다", "example": "He upended negotiations."},
        ]},
        {"paragraph": 2, "words": [
            {"word": "nascent", "meaning": "초기의", "example": "A nascent effort."},
        ]},
    ]
    db.insert_log(original_text="text", vocab=vocab, db_path=tmp_db)

    all_vocab = db.get_all_vocab(db_path=tmp_db)
    assert len(all_vocab) == 2
    words = [v["word"] for v in all_vocab]
    assert "upended" in words
    assert "nascent" in words


def test_get_random_vocab_no_data(tmp_db):
    result = db.get_random_vocab(db_path=tmp_db)
    assert result is None


# ── 복습 관련 신규 테스트 ─────────────────────────────────────────────────────

def test_create_and_finish_review_session(tmp_db):
    log_id = db.insert_log(original_text="text", db_path=tmp_db)
    session_id = db.create_review_session("1day", [log_id], db_path=tmp_db)
    assert session_id == 1

    session = db.get_review_session(session_id, db_path=tmp_db)
    assert session["session_type"] == "1day"
    assert session["finished_at"] is None

    db.finish_review_session(session_id, db_path=tmp_db)
    session = db.get_review_session(session_id, db_path=tmp_db)
    assert session["finished_at"] is not None


def test_insert_review_result_and_get_wrong(tmp_db):
    log_id = db.insert_log(original_text="text", db_path=tmp_db)
    session_id = db.create_review_session("1week", [log_id], db_path=tmp_db)

    db.insert_review_result(
        session_id=session_id,
        log_id=log_id,
        item_type="vocab",
        item_index=0,
        item_content={"word": "resilient", "meaning": "회복력 있는"},
        is_correct=False,
        db_path=tmp_db,
    )
    db.insert_review_result(
        session_id=session_id,
        log_id=log_id,
        item_type="grammar",
        item_index=0,
        item_content={"point": "so~that"},
        is_correct=True,
        db_path=tmp_db,
    )

    wrong = db.get_wrong_review_items(db_path=tmp_db)
    assert len(wrong) == 1
    assert wrong[0]["item_type"] == "vocab"

    wrong_1week = db.get_wrong_review_items(session_type="1week", db_path=tmp_db)
    assert len(wrong_1week) == 1

    wrong_1day = db.get_wrong_review_items(session_type="1day", db_path=tmp_db)
    assert len(wrong_1day) == 0


def test_get_logs_for_review_1day(tmp_db):
    """어제 생성된 기록이 1day 복습 대상에 포함되는지 확인."""
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()

    with db.get_conn(tmp_db) as conn:
        conn.execute(
            "INSERT INTO learning_logs (created_at, original_text) VALUES (?, ?)",
            (yesterday, "Yesterday's article"),
        )

    logs = db.get_logs_for_review("1day", db_path=tmp_db)
    assert len(logs) == 1
    assert logs[0]["original_text"] == "Yesterday's article"


def test_get_logs_for_review_empty(tmp_db):
    logs = db.get_logs_for_review("1day", db_path=tmp_db)
    assert logs == []


def test_get_logs_for_review_invalid_type(tmp_db):
    with pytest.raises(ValueError):
        db.get_logs_for_review("2days", db_path=tmp_db)


# ── retry 관련 테스트 ─────────────────────────────────────────────────────────

def test_get_failed_logs(tmp_db):
    """summary가 NULL이고 source_url이 있는 기록만 반환."""
    db.insert_log(original_text="text1", source_url="https://example.com/1", db_path=tmp_db)
    db.insert_log(original_text="text2", summary="요약", source_url="https://example.com/2", db_path=tmp_db)
    db.insert_log(original_text="text3", db_path=tmp_db)  # URL 없음

    failed = db.get_failed_logs(db_path=tmp_db)
    assert len(failed) == 1
    assert failed[0]["source_url"] == "https://example.com/1"


def test_update_log_analysis(tmp_db):
    log_id = db.insert_log(original_text="text", source_url="https://example.com/1", db_path=tmp_db)
    vocab = [{"word": "test", "meaning": "테스트", "example": "A test."}]
    grammar = [{"point": "passive", "explanation": "수동태", "example": "It was done."}]

    db.update_log_analysis(log_id, summary="새 요약", vocab=vocab, grammar=grammar, db_path=tmp_db)

    log = db.get_log_by_id(log_id, db_path=tmp_db)
    assert log["summary"] == "새 요약"
    assert json.loads(log["vocab"]) == vocab
    assert json.loads(log["grammar"]) == grammar
