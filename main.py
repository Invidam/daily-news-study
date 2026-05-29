VERSION = "0.6.0"  # 텍스트 직접 입력 & AI 분석

import json
import os
import random
import threading

import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from dotenv import load_dotenv

import db
import analyzer
import rss_fetcher
from crawler import is_valid_url
from logger import get_logger

load_dotenv()

logger = get_logger(__name__)

TOKEN = os.getenv("TELEGRAM_TOKEN")
if not TOKEN:
    raise RuntimeError("TELEGRAM_TOKEN is not set in .env")

bot = telebot.TeleBot(TOKEN)

HELP_TEXT = """📰 *NYT 뉴스 학습 봇* (B2\~C1 상급)

*입력 방법*
• URL 전송 → 기사 크롤링 + 분석
• 텍스트 직접 붙여넣기 → 분석

*분석 결과*
• 한국어 요약 (5\~7문장)
• 핵심 단어 5개 (뜻 + 기사 발췌 예문)
• 주요 문법/구문 2\~3가지

*명령어*
/quiz t — 오늘 학습 퀴즈 (단어+문법+요약)
/quiz 1d — 최근 1일 퀴즈 (단어+문법)
/quiz 1w — 최근 1주 퀴즈 (단어+문법)
/quiz 1m — 최근 1달 퀴즈 (단어+문법)
/random — 전체 단어 랜덤 퀴즈
/stats — 퀴즈 정답률 통계 (오늘/7일/전체)
/list — 최근 5개 학습 기록
/review 1day — 하루 전 복습
/review 1week — 일주일 전 복습
/review 1month — 한달 전 복습
/retry — 분석 실패 기사 전부 재분석
/retry <id> — 특정 기사 재분석
/version — 봇 버전 확인
/help — 이 도움말"""

# 퀴즈 진행 상태: {chat_id: {correct_word, correct_meaning, log_id}}
_quiz_state: dict[int, dict] = {}


# ── 출력 유틸 ─────────────────────────────────────────────────────────────────

MAIN_KEYBOARD = None


def _main_keyboard() -> ReplyKeyboardMarkup:
    global MAIN_KEYBOARD
    if MAIN_KEYBOARD is None:
        kb = ReplyKeyboardMarkup(resize_keyboard=True)
        kb.row(KeyboardButton("/quiz t"), KeyboardButton("/quiz 1d"))
        kb.row(KeyboardButton("/quiz 1w"), KeyboardButton("/quiz 1m"))
        kb.row(KeyboardButton("/random"), KeyboardButton("/stats"))
        kb.row(KeyboardButton("/list"), KeyboardButton("/review 1day"))
        MAIN_KEYBOARD = kb
    return MAIN_KEYBOARD


def send_long(chat_id: int, text: str, parse_mode: str = "Markdown") -> None:
    """4096자 텔레그램 제한에 맞게 분할 전송."""
    limit = 4000
    for i in range(0, len(text), limit):
        is_last = (i + limit) >= len(text)
        bot.send_message(
            chat_id,
            text[i: i + limit],
            parse_mode=parse_mode,
            reply_markup=_main_keyboard() if is_last else None,
        )


def format_analysis(log_id: int, result: dict, source_url: str | None = None) -> str:
    parts = [f"✅ *분석 완료* (ID: {log_id})\n"]

    if source_url:
        parts.append(f"🔗 {source_url}\n")

    if result.get("summary"):
        parts.append(f"*📝 요약*\n{result['summary']}\n")

    if result.get("vocab"):
        vocab_lines = ["*📚 핵심 단어*"]
        vocab_data = result["vocab"]
        # 새 구조: 단락별
        if vocab_data and isinstance(vocab_data[0], dict) and "words" in vocab_data[0]:
            for para in vocab_data:
                vocab_lines.append(f"\n*〔단락 {para['paragraph']}〕*")
                for v in para["words"]:
                    vocab_lines.append(f"• *{v['word']}* — {v['meaning']}\n  _{v['example']}_")
        else:
            # 기존 flat 구조 호환
            for v in vocab_data:
                vocab_lines.append(f"• *{v['word']}* — {v['meaning']}\n  _{v['example']}_")
        parts.append("\n".join(vocab_lines) + "\n")

    if result.get("grammar"):
        grammar = result["grammar"]
        grammar_lines = ["*🔍 문법/구문*"]
        if isinstance(grammar, list):
            for g in grammar:
                grammar_lines.append(
                    f"• *{g.get('point', '')}*\n  {g.get('explanation', '')}\n  _{g.get('example', '')}_"
                )
        else:
            grammar_lines.append(grammar)
        parts.append("\n".join(grammar_lines) + "\n")

    return "\n".join(parts)


def print_analysis(log_id: int, result: dict, source_url: str | None = None) -> None:
    """터미널에도 분석 결과 출력."""
    logger.info("=== 분석 결과 (ID: %d) ===", log_id)
    if source_url:
        logger.info("URL: %s", source_url)
    if result.get("summary"):
        logger.info("[요약]\n%s", result["summary"])
    if result.get("vocab"):
        vocab_data = result["vocab"]
        if vocab_data and isinstance(vocab_data[0], dict) and "words" in vocab_data[0]:
            for para in vocab_data:
                words = ", ".join(v["word"] for v in para["words"])
                logger.info("[단어 단락%d] %s", para["paragraph"], words)
        else:
            words = ", ".join(v["word"] for v in vocab_data)
            logger.info("[단어] %s", words)
    if result.get("grammar"):
        grammar = result["grammar"]
        if isinstance(grammar, list):
            points = ", ".join(g.get("point", "") for g in grammar)
            logger.info("[문법] %s", points)
        else:
            logger.info("[문법] %s", grammar)


def _save_and_send(chat_id: int, text: str, result: dict, source_url: str | None = None) -> None:
    """분석 결과 DB 저장 + 텔레그램 전송 + 터미널 출력 공통 처리."""
    if result.get("error"):
        log_id = db.insert_log(original_text=text, source_url=source_url)
        bot.send_message(chat_id, f"⚠️ 분석 실패 (원문 저장됨, ID: {log_id})\n오류: {result['error']}")
        logger.warning("분석 실패: %s", result["error"])
        return

    log_id = db.insert_log(
        original_text=text,
        summary=result.get("summary"),
        vocab=result.get("vocab"),
        grammar=result.get("grammar"),
        source_url=source_url,
    )
    print_analysis(log_id, result, source_url)

    reply = format_analysis(log_id, result, source_url)
    send_long(chat_id, reply)


# ── 핸들러 ────────────────────────────────────────────────────────────────────

@bot.message_handler(commands=["version"])
def handle_version(message):
    bot.send_message(message.chat.id, f"🤖 *NYT 뉴스 학습 봇* v{VERSION}", parse_mode="Markdown", reply_markup=_main_keyboard())


@bot.message_handler(commands=["start", "help"])
def handle_help(message):
    logger.info("help 요청: chat_id=%d", message.chat.id)
    bot.send_message(message.chat.id, HELP_TEXT, parse_mode="Markdown", reply_markup=_main_keyboard())


@bot.message_handler(commands=["list"])
def handle_list(message):
    logs = db.get_recent_logs(5)
    if not logs:
        bot.send_message(message.chat.id, "아직 학습 기록이 없습니다.", reply_markup=_main_keyboard())
        return

    lines = ["*📋 최근 학습 기록*\n"]
    for log in logs:
        date = log["created_at"][:10]
        preview = (log["summary"] or log["original_text"])[:60].replace("\n", " ")
        reviewed = "✅" if log["reviewed"] else "⬜"
        url_hint = f"\n  🔗 {log['source_url']}" if log.get("source_url") else ""
        lines.append(f"{reviewed} *ID {log['id']}* ({date})\n_{preview}..._{url_hint}\n")

    send_long(message.chat.id, "\n".join(lines))


@bot.message_handler(commands=["random"])
def handle_random(message):
    all_vocab = db.get_all_vocab()
    if not all_vocab:
        bot.send_message(message.chat.id, "저장된 단어가 없습니다. 뉴스를 먼저 전송해보세요.", reply_markup=_main_keyboard())
        return
    _start_quiz(message.chat.id, all_vocab, all_vocab, "random")


QUIZ_PERIOD_LABELS = {"1d": "최근 1일", "1w": "최근 1주", "1m": "최근 1달", "t": "오늘", "random": "랜덤"}

# period별 퀴즈 단계 순서
QUIZ_STEPS = {
    "1d": ["vocab", "grammar"],
    "1w": ["vocab", "grammar"],
    "1m": ["vocab", "grammar"],
    "t": ["vocab", "grammar", "summary"],
    "random": ["vocab"],
}


def _collect_grammar_pool(log_ids: list[int]) -> list[dict]:
    """log_ids에 해당하는 기사들의 문법 항목 수집."""
    pool = []
    for log_id in log_ids:
        log = db.get_log_by_id(log_id)
        if not log or not log.get("grammar"):
            continue
        try:
            grammar_list = json.loads(log["grammar"]) if isinstance(log["grammar"], str) else log["grammar"]
        except Exception:
            continue
        if isinstance(grammar_list, list):
            for g in grammar_list:
                g = dict(g)
                g["log_id"] = log_id
                pool.append(g)
    return pool


def _collect_all_grammar() -> list[dict]:
    """전체 DB에서 문법 항목 수집 (오답용)."""
    pool = []
    for log in db.get_recent_logs(50):
        if not log.get("grammar"):
            continue
        try:
            grammar_list = json.loads(log["grammar"]) if isinstance(log["grammar"], str) else log["grammar"]
        except Exception:
            continue
        if isinstance(grammar_list, list):
            pool.extend(grammar_list)
    return pool


def _send_vocab_quiz(chat_id: int, state: dict) -> bool:
    """단어 퀴즈 전송. 성공 시 True."""
    vocab_pool = state["vocab_pool"]
    all_vocab = state["all_vocab"]
    period = state["period"]

    if not vocab_pool:
        label = QUIZ_PERIOD_LABELS.get(period, period)
        bot.send_message(chat_id, f"*{label}* 학습 기록의 단어가 없습니다.", parse_mode="Markdown")
        return False
    if len(all_vocab) < 4:
        bot.send_message(chat_id, "단어가 4개 이상 필요합니다. 뉴스를 더 분석해보세요.")
        return False

    correct = random.choice(vocab_pool)
    distractor_pool = [w for w in all_vocab if w["word"] != correct["word"]]
    if len(distractor_pool) < 3:
        bot.send_message(chat_id, "오답 보기를 만들 단어가 부족합니다. 뉴스를 더 분석해보세요.")
        return False

    distractors = random.sample(distractor_pool, 3)
    choices = [correct["meaning"]] + [w["meaning"] for w in distractors]
    random.shuffle(choices)

    state.update({
        "quiz_type": "vocab",
        "correct_answer": correct["meaning"],
        "correct_word": correct["word"],
        "log_id": correct["log_id"],
    })
    _quiz_state[chat_id] = state

    markup = InlineKeyboardMarkup()
    for choice in choices:
        markup.add(InlineKeyboardButton(choice, callback_data=f"quiz:{choice}"))

    label = QUIZ_PERIOD_LABELS.get(period, period)
    bot.send_message(
        chat_id,
        f"*📝 단어 퀴즈* ({label})\n\n*{correct['word']}* 의 뜻은?",
        parse_mode="Markdown",
        reply_markup=markup,
    )
    logger.info("단어 퀴즈 전송: chat_id=%d word=%s period=%s", chat_id, correct["word"], period)
    return True


def _send_grammar_quiz(chat_id: int, state: dict) -> bool:
    """문법 퀴즈 전송. 성공 시 True."""
    vocab_pool = state["vocab_pool"]
    period = state["period"]

    log_ids = list({w["log_id"] for w in vocab_pool})
    grammar_pool = _collect_grammar_pool(log_ids)
    all_grammar = _collect_all_grammar()

    if not grammar_pool or len(all_grammar) < 4:
        return False

    correct = random.choice(grammar_pool)
    distractor_pool = [g for g in all_grammar if g.get("explanation") != correct.get("explanation")]
    if len(distractor_pool) < 3:
        return False

    distractors = random.sample(distractor_pool, 3)
    choices = [correct["explanation"]] + [g["explanation"] for g in distractors]
    random.shuffle(choices)

    state.update({
        "quiz_type": "grammar",
        "correct_answer": correct["explanation"],
        "correct_point": correct.get("point", ""),
        "log_id": correct["log_id"],
    })
    _quiz_state[chat_id] = state

    markup = InlineKeyboardMarkup()
    for choice in choices:
        markup.add(InlineKeyboardButton(choice[:50], callback_data=f"quiz:{choice[:50]}"))

    label = QUIZ_PERIOD_LABELS.get(period, period)
    bot.send_message(
        chat_id,
        f"*📝 문법 퀴즈* ({label})\n\n*{correct.get('point', '?')}* 의 설명은?",
        parse_mode="Markdown",
        reply_markup=markup,
    )
    logger.info("문법 퀴즈 전송: chat_id=%d point=%s", chat_id, correct.get("point"))
    return True


def _send_summary_quiz(chat_id: int, state: dict) -> bool:
    """요약 퀴즈 전송 (today 전용). 성공 시 True, 데이터 부족 시 False."""
    period = state["period"]

    # 오늘자 기사에서 정답 후보 수집
    today_logs = db.get_today_logs()
    summary_pool = [log for log in today_logs if log.get("summary")]
    today_log_ids = {log["id"] for log in today_logs}

    all_logs = db.get_recent_logs(20)
    distractor_pool = [log for log in all_logs if log.get("summary") and log["id"] not in today_log_ids]

    if not summary_pool or len(distractor_pool) < 3:
        return False

    correct = random.choice(summary_pool)
    correct_summary = correct["summary"].split("\n")[0][:80]
    distractors = random.sample(distractor_pool, 3)
    choices = [correct_summary] + [d["summary"].split("\n")[0][:80] for d in distractors]
    random.shuffle(choices)

    today_vocab = state.get("vocab_pool", [])
    hint_words = [w["word"] for w in today_vocab if w["log_id"] == correct["id"]]
    hint = f"\n힌트 단어: *{hint_words[0]}*" if hint_words else ""

    state.update({
        "quiz_type": "summary",
        "correct_answer": correct_summary,
        "log_id": correct["log_id"],
    })
    _quiz_state[chat_id] = state

    markup = InlineKeyboardMarkup()
    for choice in choices:
        markup.add(InlineKeyboardButton(choice, callback_data=f"quiz:{choice}"))

    label = QUIZ_PERIOD_LABELS.get(period, period)
    bot.send_message(
        chat_id,
        f"*📝 내용 퀴즈* ({label}){hint}\n\n오늘 학습한 기사의 요약은?",
        parse_mode="Markdown",
        reply_markup=markup,
    )
    logger.info("요약 퀴즈 전송: chat_id=%d log_id=%d", chat_id, correct["log_id"])
    return True


_QUIZ_SENDERS = {
    "vocab": _send_vocab_quiz,
    "grammar": _send_grammar_quiz,
    "summary": _send_summary_quiz,
}


def _advance_quiz(chat_id: int, state: dict) -> None:
    """남은 단계를 순서대로 시도. 불가한 단계는 스킵. 모두 소진 시 세션 종료."""
    remaining = state.get("remaining_steps", [])
    while remaining:
        next_step = remaining.pop(0)
        state["remaining_steps"] = remaining
        sender = _QUIZ_SENDERS.get(next_step)
        if sender and sender(chat_id, state):
            return
        # 전송 실패(데이터 부족)면 다음 단계로 계속

    if state.get("session_id"):
        db.finish_review_session(state["session_id"])
    bot.send_message(chat_id, "✅ 퀴즈 완료! `/stats` 로 정답률을 확인하세요.", parse_mode="Markdown", reply_markup=_main_keyboard())


def _start_quiz(chat_id: int, vocab_pool: list[dict], all_vocab: list[dict], period: str) -> None:
    """퀴즈 세션 시작."""
    log_ids = list({w["log_id"] for w in vocab_pool}) if vocab_pool else []
    session_id = db.create_review_session(period, log_ids)
    steps = QUIZ_STEPS.get(period, ["vocab"])
    state = {
        "period": period,
        "session_id": session_id,
        "vocab_pool": vocab_pool,
        "all_vocab": all_vocab,
        "remaining_steps": steps[1:],
    }
    if not _send_vocab_quiz(chat_id, state):
        db.finish_review_session(session_id)


@bot.message_handler(commands=["quiz"])
def handle_quiz(message):
    parts = message.text.strip().split()
    valid_periods = {"1d", "1w", "1m", "t"}
    if len(parts) < 2 or parts[1] not in valid_periods:
        bot.send_message(
            message.chat.id,
            "사용법: `/quiz <t|1d|1w|1m>`\n예: `/quiz t`",
            parse_mode="Markdown",
        )
        return

    period = parts[1]
    if period == "t":
        vocab_pool = db.get_vocab_today()
    else:
        try:
            vocab_pool = db.get_vocab_by_period(period)
        except ValueError as e:
            bot.send_message(message.chat.id, str(e))
            return

    all_vocab = db.get_all_vocab()
    _start_quiz(message.chat.id, vocab_pool, all_vocab, period)


@bot.callback_query_handler(func=lambda call: call.data.startswith("quiz:"))
def handle_quiz_answer(call):
    chat_id = call.message.chat.id
    state = _quiz_state.pop(chat_id, None)
    if state is None:
        bot.answer_callback_query(call.id, "퀴즈 세션이 만료되었습니다. /quiz 로 다시 시작하세요.")
        return

    selected = call.data[len("quiz:"):]
    is_correct = selected == state["correct_answer"]
    quiz_type = state["quiz_type"]

    if quiz_type == "vocab":
        if is_correct:
            feedback = f"⭕ *정답!*\n*{state['correct_word']}* = {state['correct_answer']}"
        else:
            feedback = f"❌ *오답!*\n선택: {selected}\n정답: *{state['correct_word']}* = {state['correct_answer']}"
        item_content = {"word": state["correct_word"], "meaning": state["correct_answer"]}
    elif quiz_type == "grammar":
        if is_correct:
            feedback = f"⭕ *정답!*\n*{state['correct_point']}*\n{state['correct_answer']}"
        else:
            feedback = f"❌ *오답!*\n선택: {selected}\n정답: *{state['correct_point']}*\n{state['correct_answer']}"
        item_content = {"point": state["correct_point"], "explanation": state["correct_answer"]}
    else:  # summary
        if is_correct:
            feedback = f"⭕ *정답!*\n{state['correct_answer']}"
        else:
            feedback = f"❌ *오답!*\n선택: {selected}\n정답: {state['correct_answer']}"
        item_content = {"summary": state["correct_answer"]}

    db.insert_review_result(
        log_id=state["log_id"],
        item_type=quiz_type,
        item_index=0,
        item_content=item_content,
        is_correct=is_correct,
        session_id=state.get("session_id"),
    )

    bot.edit_message_text(
        feedback,
        chat_id=chat_id,
        message_id=call.message.message_id,
        parse_mode="Markdown",
    )
    bot.answer_callback_query(call.id)
    logger.info("퀴즈 답변: chat_id=%d type=%s correct=%s", chat_id, quiz_type, is_correct)

    _advance_quiz(chat_id, state)


@bot.message_handler(commands=["stats"])
def handle_stats(message):
    stats = db.get_quiz_stats()

    def fmt(s: dict) -> str:
        total = s["total"]
        if total == 0:
            return "기록 없음"
        pct = s["correct"] / total * 100
        return f"{s['correct']}/{total} ({pct:.0f}%)"

    text = (
        "*📊 퀴즈 정답률 통계*\n\n"
        f"• 오늘:      {fmt(stats['today'])}\n"
        f"• 최근 7일:  {fmt(stats['week'])}\n"
        f"• 전체:      {fmt(stats['all'])}"
    )
    bot.send_message(message.chat.id, text, parse_mode="Markdown", reply_markup=_main_keyboard())
    logger.info("stats 조회: chat_id=%d", message.chat.id)


@bot.message_handler(commands=["review"])
def handle_review(message):
    parts = message.text.strip().split()
    valid_types = {"1day": "하루 전", "1week": "일주일 전", "1month": "한달 전"}

    if len(parts) < 2 or parts[1] not in valid_types:
        bot.send_message(
            message.chat.id,
            "사용법: `/review <1day|1week|1month>`\n예: `/review 1day`",
            parse_mode="Markdown",
        )
        return

    session_type = parts[1]
    label = valid_types[session_type]

    try:
        logs = db.get_logs_for_review(session_type)
    except ValueError as e:
        bot.send_message(message.chat.id, str(e))
        return

    if not logs:
        bot.send_message(message.chat.id, f"*{label}* 학습 기록이 없습니다.", parse_mode="Markdown")
        return

    log_ids = [log["id"] for log in logs]
    session_id = db.create_review_session(session_type, log_ids)
    logger.info("복습 세션 시작: type=%s logs=%s", session_type, log_ids)

    lines = [f"*📖 {label} 복습* (세션 ID: {session_id})\n총 {len(logs)}개 기사\n"]

    for log in logs:
        date = log["created_at"][:10]
        summary = (log["summary"] or "요약 없음")[:80].replace("\n", " ")
        lines.append(f"*ID {log['id']}* ({date})\n{summary}...\n")

        # 단어 복습
        if log.get("vocab"):
            vocab_data = json.loads(log["vocab"])
            lines.append("*📚 단어*")
            # 새 구조: 단락별
            if vocab_data and isinstance(vocab_data[0], dict) and "words" in vocab_data[0]:
                for para in vocab_data:
                    lines.append(f"  *〔단락 {para['paragraph']}〕*")
                    for i, v in enumerate(para["words"]):
                        lines.append(f"  {i+1}. *{v['word']}* — {v['meaning']}\n     _{v['example']}_")
            else:
                for i, v in enumerate(vocab_data):
                    lines.append(f"  {i+1}. *{v['word']}* — {v['meaning']}\n     _{v['example']}_")

        # 문법 복습
        if log.get("grammar"):
            grammar = log["grammar"]
            lines.append("*🔍 문법*")
            try:
                grammar_list = json.loads(grammar) if isinstance(grammar, str) else grammar
                if isinstance(grammar_list, list):
                    for g in grammar_list:
                        lines.append(f"  • *{g.get('point','')}*\n    {g.get('explanation','')}")
                else:
                    lines.append(f"  {grammar}")
            except Exception:
                lines.append(f"  {grammar}")
        lines.append("")

    db.finish_review_session(session_id)
    send_long(message.chat.id, "\n".join(lines))


@bot.message_handler(commands=["retry"])
def handle_retry(message):
    parts = message.text.strip().split()
    chat_id = message.chat.id

    if len(parts) >= 2:
        # /retry <id>
        try:
            log_id = int(parts[1])
        except ValueError:
            bot.send_message(chat_id, "사용법: `/retry` 또는 `/retry <id>`", parse_mode="Markdown")
            return
        log = db.get_log_by_id(log_id)
        if not log:
            bot.send_message(chat_id, f"ID {log_id} 기록을 찾을 수 없습니다.")
            return
        if not log.get("source_url"):
            bot.send_message(chat_id, f"ID {log_id}에 URL이 없어 재분석할 수 없습니다.")
            return
        targets = [log]
    else:
        # /retry — 실패 기록 전부
        targets = db.get_failed_logs()
        if not targets:
            bot.send_message(chat_id, "재분석할 실패 기록이 없습니다.", reply_markup=_main_keyboard())
            return

    bot.send_message(chat_id, f"⏳ {len(targets)}건 재분석 시작...")
    logger.info("retry 시작: %d건", len(targets))

    success, fail = 0, 0
    for log in targets:
        try:
            result = analyzer.analyze_from_url(log["source_url"])
            if result.get("error"):
                fail += 1
                bot.send_message(chat_id, f"❌ ID {log['id']} 재분석 실패: {result['error']}")
                continue
            db.update_log_analysis(
                log["id"],
                summary=result.get("summary"),
                vocab=result.get("vocab"),
                grammar=result.get("grammar"),
            )
            success += 1
            reply = format_analysis(log["id"], result, log["source_url"])
            send_long(chat_id, reply)
        except Exception as e:
            fail += 1
            logger.error("retry 실패: id=%d err=%s", log["id"], e)
            bot.send_message(chat_id, f"❌ ID {log['id']} 오류: {e}")

    bot.send_message(
        chat_id,
        f"✅ 재분석 완료: 성공 {success}건, 실패 {fail}건",
        reply_markup=_main_keyboard(),
    )
    logger.info("retry 완료: success=%d fail=%d", success, fail)


@bot.message_handler(func=lambda m: m.text and is_valid_url(m.text.strip()))
def handle_url(message):
    url = message.text.strip()
    logger.info("URL 입력: %s (chat_id=%d)", url, message.chat.id)
    bot.send_message(message.chat.id, "⏳ 기사를 가져오는 중입니다...")

    result = analyzer.analyze_from_url(url)
    _save_and_send(message.chat.id, url, result, source_url=url)


MIN_TEXT_INPUT = 200  # 분석 가능한 최소 텍스트 길이


@bot.message_handler(func=lambda m: m.text and len(m.text.strip()) >= MIN_TEXT_INPUT)
def handle_text(message):
    text = message.text.strip()
    logger.info("텍스트 직접 입력: %d자 (chat_id=%d)", len(text), message.chat.id)
    bot.send_message(message.chat.id, "⏳ 텍스트를 분석하는 중입니다...")

    result = analyzer.analyze(text)
    _save_and_send(message.chat.id, text, result)


def rss_notify(log_id: int, article, result: dict) -> None:
    """RSS로 새 기사 발견 시 텔레그램으로 알림."""
    chat_id = os.getenv("NOTIFY_CHAT_ID")
    if not chat_id:
        return
    logger.info("RSS 알림 전송: log_id=%d title=%s", log_id, article.title)
    if result.get("error"):
        bot.send_message(
            int(chat_id),
            f"📡 *RSS 새 기사 저장됨* (ID: {log_id})\n_{article.title}_\n\n⚠️ 분석 실패: {result['error']}",
            parse_mode="Markdown",
        )
        return
    reply = f"📡 *RSS 새 기사 발견!*\n_{article.title}_\n\n" + format_analysis(log_id, result, article.url)
    send_long(int(chat_id), reply)


if __name__ == "__main__":

    logger.info("daily-news-study v%s 시작", VERSION)
    print(f"daily-news-study v{VERSION}")

    db.init_db()

    rss_thread = threading.Thread(
        target=rss_fetcher.start_polling,
        kwargs={"notify_fn": rss_notify, "interval": 300},
        daemon=True,
    )
    rss_thread.start()
    logger.info("RSS polling 시작 (1시간 간격)")
    logger.info("봇 시작...")
    bot.infinity_polling()
