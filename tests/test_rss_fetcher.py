from unittest.mock import patch, MagicMock

import pytest

import db
import rss_fetcher
from rss_fetcher import Article, fetch_articles, process_new_articles


def make_entry(title: str, link: str, summary: str = "Some summary") -> MagicMock:
    entry = MagicMock()
    entry.get = lambda key, default="": {
        "title": title,
        "link": link,
        "summary": summary,
    }.get(key, default)
    return entry


def make_feed(entries: list) -> MagicMock:
    feed = MagicMock()
    feed.entries = entries
    return feed


@patch("rss_fetcher.requests.get")
@patch("rss_fetcher.feedparser.parse")
def test_fetch_articles_filters_briefing_url(mock_parse, mock_get):
    mock_get.return_value = MagicMock(content=b"")
    mock_parse.return_value = make_feed([
        make_entry("Hanging Up", "https://nyt.com/2026/03/07/briefing/hanging-up.html", "Summary A"),
        make_entry("War in Iran latest updates", "https://nyt.com/world/iran", "Summary B"),
        make_entry("Today's Morning Newsletter", "https://nyt.com/3", "Summary C"),
    ])

    articles = fetch_articles(["https://fake-rss.com"])

    urls = [a.url for a in articles]
    assert "https://nyt.com/2026/03/07/briefing/hanging-up.html" in urls  # /briefing/ URL
    assert "https://nyt.com/3" in urls                                      # 키워드 매칭
    assert "https://nyt.com/world/iran" not in urls                         # 해당 없음


@patch("rss_fetcher.requests.get")
@patch("rss_fetcher.feedparser.parse")
def test_fetch_articles_no_match(mock_parse, mock_get):
    mock_get.return_value = MagicMock(content=b"")
    mock_parse.return_value = make_feed([
        make_entry("Sports: Yankees Win", "https://nyt.com/sport"),
        make_entry("Tech: AI Revolution", "https://nyt.com/tech"),
    ])

    articles = fetch_articles(["https://fake-rss.com"])
    assert articles == []


@patch("rss_fetcher.requests.get")
@patch("rss_fetcher.feedparser.parse")
def test_fetch_articles_text_combines_title_and_summary(mock_parse, mock_get):
    mock_get.return_value = MagicMock(content=b"")
    mock_parse.return_value = make_feed([
        make_entry("Hanging Up", "https://nyt.com/briefing/hanging-up.html", "Today's top stories."),
    ])

    articles = fetch_articles(["https://fake-rss.com"])
    assert "Hanging Up" in articles[0].text
    assert "Today's top stories." in articles[0].text


@patch("rss_fetcher.analyzer.analyze")
@patch("rss_fetcher.fetch_articles")
def test_process_new_articles_saves_new(mock_fetch, mock_analyze, tmp_path):
    db_path = str(tmp_path / "test.db")
    db.init_db(db_path)

    mock_fetch.return_value = [
        Article(title="Morning Briefing", url="https://nyt.com/1", summary="s", text="article text")
    ]
    mock_analyze.return_value = {
        "summary": "요약", "vocab": [], "grammar": "문법", "quiz": [], "error": None
    }

    ids = process_new_articles(db_path=db_path)
    assert len(ids) == 1
    log = db.get_log_by_id(ids[0], db_path=db_path)
    assert log["source_url"] == "https://nyt.com/1"
    assert log["summary"] == "요약"


@patch("rss_fetcher.analyzer.analyze")
@patch("rss_fetcher.fetch_articles")
def test_process_new_articles_skips_duplicate(mock_fetch, mock_analyze, tmp_path):
    db_path = str(tmp_path / "test.db")
    db.init_db(db_path)

    # 이미 저장된 URL
    db.insert_log(original_text="old", source_url="https://nyt.com/1", db_path=db_path)

    mock_fetch.return_value = [
        Article(title="Morning Briefing", url="https://nyt.com/1", summary="s", text="article text")
    ]

    ids = process_new_articles(db_path=db_path)
    assert ids == []
    mock_analyze.assert_not_called()


@patch("rss_fetcher.analyzer.analyze")
@patch("rss_fetcher.fetch_articles")
def test_process_new_articles_saves_on_analyze_error(mock_fetch, mock_analyze, tmp_path):
    db_path = str(tmp_path / "test.db")
    db.init_db(db_path)

    mock_fetch.return_value = [
        Article(title="Morning Briefing", url="https://nyt.com/2", summary="s", text="text")
    ]
    mock_analyze.return_value = {
        "summary": None, "vocab": None, "grammar": None, "quiz": None, "error": "API error"
    }

    ids = process_new_articles(db_path=db_path)
    assert len(ids) == 1
    log = db.get_log_by_id(ids[0], db_path=db_path)
    assert log["source_url"] == "https://nyt.com/2"
    assert log["summary"] is None


@patch("rss_fetcher.analyzer.analyze")
@patch("rss_fetcher.fetch_articles")
def test_process_new_articles_calls_notify(mock_fetch, mock_analyze, tmp_path):
    db_path = str(tmp_path / "test.db")
    db.init_db(db_path)

    mock_fetch.return_value = [
        Article(title="Morning Briefing", url="https://nyt.com/3", summary="s", text="text")
    ]
    mock_analyze.return_value = {
        "summary": "요약", "vocab": [], "grammar": "", "quiz": [], "error": None
    }

    notify_calls = []
    process_new_articles(notify_fn=lambda lid, art, res: notify_calls.append(lid), db_path=db_path)
    assert len(notify_calls) == 1
