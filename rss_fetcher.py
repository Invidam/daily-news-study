import time
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta

import feedparser
import requests

import db
import analyzer
from crawler import fetch_article_text
from logger import get_logger

KST = timezone(timedelta(hours=9))

logger = get_logger(__name__)

RSS_FEEDS = [
    "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml",
]

KEYWORDS = ["morning briefing", "the morning", "morning newsletter"]

_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; daily-news-study/1.0)"}


@dataclass
class Article:
    title: str
    url: str
    summary: str  # RSS 요약 (본문 아님)
    text: str     # fallback 분석용 텍스트 (title + RSS summary)


def fetch_articles(feed_urls: list[str] = RSS_FEEDS) -> list[Article]:
    """RSS 피드에서 Morning Briefing 기사 목록 반환."""
    articles = []
    seen_urls = set()
    for url in feed_urls:
        try:
            resp = requests.get(url, headers=_HEADERS, timeout=10)
            feed = feedparser.parse(resp.content)
        except Exception as e:
            logger.warning("RSS 피드 가져오기 실패: %s — %s", url, e)
            continue

        for entry in feed.entries:
            title = entry.get("title", "")
            link = entry.get("link", "")
            summary = entry.get("summary", "")

            if link in seen_urls:
                continue
            seen_urls.add(link)

            if "/briefing/" not in link and not any(kw in title.lower() for kw in KEYWORDS):
                continue

            text = f"{title}\n\n{summary}".strip()
            articles.append(Article(title=title, url=link, summary=summary, text=text))

    logger.info("RSS 수집 완료: %d건", len(articles))
    return articles


def process_new_articles(
    notify_fn=None,
    feed_urls: list[str] = RSS_FEEDS,
    db_path: str = db.DB_PATH,
) -> list[int]:
    """
    새 기사 감지 → 크롤링 시도 → 분석 → DB 저장 → 알림.
    크롤링 실패 시 RSS summary로 fallback.
    """
    articles = fetch_articles(feed_urls)
    saved_ids = []

    for article in articles:
        if db.is_url_saved(article.url, db_path=db_path):
            logger.info("이미 처리된 기사 스킵: %s", article.url)
            continue

        logger.info("새 기사 처리 중: %s", article.title)

        # 크롤링 시도 → 실패 시 RSS summary fallback
        try:
            full_text = fetch_article_text(article.url)
            logger.info("크롤링 성공, 본문으로 분석")
        except Exception as e:
            logger.warning("크롤링 실패, fallback 사용: %s", e)
            full_text = article.text

        result = analyzer.analyze(full_text)

        log_id = db.insert_log(
            original_text=full_text,
            summary=result.get("summary"),
            vocab=result.get("vocab"),
            grammar=result.get("grammar"),
            source_url=article.url,
            db_path=db_path,
        )

        if result.get("error"):
            logger.warning("분석 실패 (원문만 저장): %s", result["error"])

        saved_ids.append(log_id)

        if notify_fn:
            notify_fn(log_id, article, result)

    return saved_ids


def _in_fetch_window(hour_start: int = 10, hour_end: int = 11) -> bool:
    """현재 한국시간이 수집 시간대(기본 10~11시)인지 확인."""
    now_kst = datetime.now(KST)
    return hour_start <= now_kst.hour < hour_end


def start_polling(
    notify_fn=None,
    interval: int = 300,
    feed_urls: list[str] = RSS_FEEDS,
    db_path: str = db.DB_PATH,
) -> None:
    """RSS를 주기적으로 polling. 한국시간 10~11시에만 수집."""
    logger.info("RSS polling 시작 (간격: %ds, KST 10~11시)", interval)
    while True:
        if _in_fetch_window():
            try:
                ids = process_new_articles(notify_fn=notify_fn, feed_urls=feed_urls, db_path=db_path)
                if ids:
                    logger.info("새 기사 %d건 처리 완료: %s", len(ids), ids)
                else:
                    logger.info("새 기사 없음")
            except Exception as e:
                logger.error("polling 오류: %s", e)
        else:
            now_kst = datetime.now(KST)
            logger.debug("수집 시간대 아님 (현재 KST %02d:%02d)", now_kst.hour, now_kst.minute)
        time.sleep(interval)
