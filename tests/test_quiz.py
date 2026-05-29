"""퀴즈 기능 테스트."""
from unittest.mock import MagicMock, patch

import pytest

import db
import main


@pytest.fixture
def tmp_db(tmp_path):
    path = str(tmp_path / "test.db")
    db.init_db(path)
    return path


@pytest.fixture
def db_with_vocab(tmp_db):
    """4개 이상의 단어가 있는 DB."""
    vocab_sets = [
        [
            {"word": "ephemeral", "meaning": "덧없는", "example": "Life is ephemeral."},
            {"word": "resilient", "meaning": "회복력 있는", "example": "She is resilient."},
        ],
        [
            {"word": "pivotal", "meaning": "중요한", "example": "A pivotal moment."},
            {"word": "cautious", "meaning": "신중한", "example": "They remain cautious."},
            {"word": "stubborn", "meaning": "완고한", "example": "Stubborn inflation persists."},
        ],
    ]
    for vocab in vocab_sets:
        db.insert_log(original_text="Article text", vocab=vocab, db_path=tmp_db)
    return tmp_db


# ── get_all_vocab ─────────────────────────────────────────────────────────────

def test_get_all_vocab_returns_all_words(db_with_vocab):
    all_vocab = db.get_all_vocab(db_path=db_with_vocab)
    assert len(all_vocab) == 5
    words = {v["word"] for v in all_vocab}
    assert "ephemeral" in words
    assert "stubborn" in words


def test_get_all_vocab_empty_db(tmp_db):
    assert db.get_all_vocab(db_path=tmp_db) == []


def test_get_all_vocab_has_log_id(db_with_vocab):
    all_vocab = db.get_all_vocab(db_path=db_with_vocab)
    for word in all_vocab:
        assert "log_id" in word


# ── get_vocab_by_period ───────────────────────────────────────────────────────

def test_get_vocab_by_period_returns_words(db_with_vocab):
    result = db.get_vocab_by_period("1d", db_path=db_with_vocab)
    assert len(result) == 5  # 방금 저장했으니 오늘 범위에 포함


def test_get_vocab_by_period_invalid(tmp_db):
    with pytest.raises(ValueError):
        db.get_vocab_by_period("2d", db_path=tmp_db)


# ── get_quiz_stats ────────────────────────────────────────────────────────────

def test_get_quiz_stats_empty(tmp_db):
    stats = db.get_quiz_stats(db_path=tmp_db)
    assert stats["today"]["total"] == 0
    assert stats["week"]["total"] == 0
    assert stats["all"]["total"] == 0


def test_get_quiz_stats_counts_correctly(tmp_db):
    log_id = db.insert_log(original_text="text", db_path=tmp_db)
    db.insert_review_result(log_id=log_id, item_type="vocab", item_index=0,
                            item_content={}, is_correct=True, db_path=tmp_db)
    db.insert_review_result(log_id=log_id, item_type="vocab", item_index=1,
                            item_content={}, is_correct=False, db_path=tmp_db)
    db.insert_review_result(log_id=log_id, item_type="vocab", item_index=2,
                            item_content={}, is_correct=True, db_path=tmp_db)

    stats = db.get_quiz_stats(db_path=tmp_db)
    assert stats["today"]["total"] == 3
    assert stats["today"]["correct"] == 2
    assert stats["all"]["total"] == 3
    assert stats["all"]["correct"] == 2


# ── /quiz 핸들러 ──────────────────────────────────────────────────────────────

def _make_message(chat_id: int, text: str):
    msg = MagicMock()
    msg.chat.id = chat_id
    msg.text = text
    return msg


def _make_callback(chat_id: int, message_id: int, data: str):
    call = MagicMock()
    call.message.chat.id = chat_id
    call.message.message_id = message_id
    call.data = data
    return call


@patch("main.db.get_vocab_by_period")
@patch("main.db.get_all_vocab")
@patch("main.db.create_review_session", return_value=1)
@patch("main.bot.send_message")
def test_quiz_sends_4_choices(mock_send, mock_session, mock_get_all, mock_get_period):
    vocab = [
        {"word": "ephemeral", "meaning": "덧없는", "log_id": 1},
        {"word": "resilient", "meaning": "회복력 있는", "log_id": 1},
        {"word": "pivotal", "meaning": "중요한", "log_id": 2},
        {"word": "cautious", "meaning": "신중한", "log_id": 2},
    ]
    mock_get_period.return_value = vocab
    mock_get_all.return_value = vocab
    main._quiz_state.clear()

    msg = _make_message(chat_id=100, text="/quiz 1d")
    main.handle_quiz(msg)

    mock_send.assert_called_once()
    markup = mock_send.call_args[1]["reply_markup"]
    all_buttons = [btn for row in markup.keyboard for btn in row]
    assert len(all_buttons) == 4


@patch("main.db.get_vocab_by_period")
@patch("main.db.get_all_vocab")
@patch("main.db.create_review_session", return_value=1)
@patch("main.bot.send_message")
def test_quiz_state_has_session_id(mock_send, mock_session, mock_get_all, mock_get_period):
    vocab = [
        {"word": "ephemeral", "meaning": "덧없는", "log_id": 1},
        {"word": "resilient", "meaning": "회복력 있는", "log_id": 1},
        {"word": "pivotal", "meaning": "중요한", "log_id": 2},
        {"word": "cautious", "meaning": "신중한", "log_id": 2},
    ]
    mock_get_period.return_value = vocab
    mock_get_all.return_value = vocab
    main._quiz_state.clear()

    msg = _make_message(chat_id=200, text="/quiz 1w")
    main.handle_quiz(msg)

    assert 200 in main._quiz_state
    assert main._quiz_state[200]["session_id"] == 1


@patch("main.bot.send_message")
def test_quiz_missing_period_arg(mock_send):
    main._quiz_state.clear()
    msg = _make_message(chat_id=300, text="/quiz")
    main.handle_quiz(msg)
    mock_send.assert_called_once()
    assert "1d|1w|1m" in mock_send.call_args[0][1]


@patch("main.bot.send_message")
def test_quiz_invalid_period(mock_send):
    main._quiz_state.clear()
    msg = _make_message(chat_id=301, text="/quiz 2d")
    main.handle_quiz(msg)
    mock_send.assert_called_once()
    assert "1d|1w|1m" in mock_send.call_args[0][1]


# ── 콜백 핸들러 ───────────────────────────────────────────────────────────────

@patch("main.db.finish_review_session")
@patch("main.db.insert_review_result")
@patch("main.bot.send_message")
@patch("main.bot.answer_callback_query")
@patch("main.bot.edit_message_text")
def test_quiz_correct_answer(mock_edit, mock_answer, mock_send, mock_insert, mock_finish):
    main._quiz_state[400] = {
        "quiz_type": "vocab",
        "correct_word": "ephemeral",
        "correct_answer": "덧없는",
        "log_id": 1,
        "session_id": 5,
        "period": "1d",
        "vocab_pool": [],
        "all_vocab": [],
        "remaining_steps": [],
    }

    call = _make_callback(chat_id=400, message_id=99, data="quiz:덧없는")
    main.handle_quiz_answer(call)

    edit_text = mock_edit.call_args[0][0]
    assert "정답" in edit_text
    assert "ephemeral" in edit_text
    assert mock_insert.call_args.kwargs["is_correct"] is True
    assert 400 not in main._quiz_state


@patch("main.db.finish_review_session")
@patch("main.db.insert_review_result")
@patch("main.bot.send_message")
@patch("main.bot.answer_callback_query")
@patch("main.bot.edit_message_text")
def test_quiz_wrong_answer(mock_edit, mock_answer, mock_send, mock_insert, mock_finish):
    main._quiz_state[500] = {
        "quiz_type": "vocab",
        "correct_word": "ephemeral",
        "correct_answer": "덧없는",
        "log_id": 1,
        "session_id": 6,
        "period": "1d",
        "vocab_pool": [],
        "all_vocab": [],
        "remaining_steps": [],
    }

    call = _make_callback(chat_id=500, message_id=99, data="quiz:회복력 있는")
    main.handle_quiz_answer(call)

    edit_text = mock_edit.call_args[0][0]
    assert "오답" in edit_text
    assert "덧없는" in edit_text
    assert mock_insert.call_args.kwargs["is_correct"] is False
    assert 500 not in main._quiz_state


@patch("main.bot.answer_callback_query")
def test_quiz_expired_session(mock_answer):
    main._quiz_state.clear()
    call = _make_callback(chat_id=600, message_id=99, data="quiz:덧없는")
    main.handle_quiz_answer(call)
    assert "만료" in mock_answer.call_args[0][1]


# ── /stats 핸들러 ─────────────────────────────────────────────────────────────

@patch("main.db.get_quiz_stats")
@patch("main.bot.send_message")
def test_stats_shows_rates(mock_send, mock_stats):
    mock_stats.return_value = {
        "today": {"total": 5, "correct": 4},
        "week":  {"total": 20, "correct": 15},
        "all":   {"total": 50, "correct": 35},
    }
    msg = _make_message(chat_id=700, text="/stats")
    main.handle_stats(msg)

    text = mock_send.call_args[0][1]
    assert "4/5" in text
    assert "15/20" in text
    assert "35/50" in text


@patch("main.db.get_quiz_stats")
@patch("main.bot.send_message")
def test_stats_no_data(mock_send, mock_stats):
    mock_stats.return_value = {
        "today": {"total": 0, "correct": 0},
        "week":  {"total": 0, "correct": 0},
        "all":   {"total": 0, "correct": 0},
    }
    msg = _make_message(chat_id=800, text="/stats")
    main.handle_stats(msg)

    text = mock_send.call_args[0][1]
    assert "기록 없음" in text


# ── handle_text (텍스트 직접 입력) ────────────────────────────────────────────

SAMPLE_LONG_TEXT = "A" * 300  # MIN_TEXT_INPUT(200) 이상


@patch("main.analyzer.analyze")
@patch("main.db.insert_log", return_value=1)
@patch("main.bot.send_message")
def test_handle_text_calls_analyze(mock_send, mock_insert, mock_analyze):
    mock_analyze.return_value = {
        "summary": "테스트 요약",
        "vocab": [{"word": "test", "meaning": "테스트", "example": "A test."}],
        "grammar": [{"point": "passive", "explanation": "수동태", "example": "It was tested."}],
        "error": None,
    }
    msg = _make_message(chat_id=900, text=SAMPLE_LONG_TEXT)
    main.handle_text(msg)

    mock_analyze.assert_called_once_with(SAMPLE_LONG_TEXT)
    # "분석하는 중" 안내 + 분석 결과 전송
    assert mock_send.call_count >= 2


@patch("main.analyzer.analyze")
@patch("main.db.insert_log", return_value=2)
@patch("main.bot.send_message")
def test_handle_text_error_reports_failure(mock_send, mock_insert, mock_analyze):
    mock_analyze.return_value = {
        "summary": None, "vocab": None, "grammar": None,
        "error": "claude -p 실패",
    }
    msg = _make_message(chat_id=901, text=SAMPLE_LONG_TEXT)
    main.handle_text(msg)

    mock_analyze.assert_called_once()
    texts = [c[0][1] for c in mock_send.call_args_list]
    assert any("실패" in t for t in texts)


@patch("main.analyzer.analyze")
@patch("main.bot.send_message")
def test_handle_text_no_article_html(mock_send, mock_analyze):
    """텍스트 직접 입력 시 article_html 없이 분석 결과만 전송."""
    mock_analyze.return_value = {
        "summary": "요약", "vocab": [], "grammar": [],
        "error": None,
    }
    msg = _make_message(chat_id=902, text=SAMPLE_LONG_TEXT)
    main.handle_text(msg)

    # send_article_html은 호출되지 않아야 함 (article_html이 없으므로)
    texts = [c[0][1] for c in mock_send.call_args_list]
    assert not any("기사 원문" in t for t in texts)