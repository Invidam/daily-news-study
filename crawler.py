from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from logger import get_logger

logger = get_logger(__name__)

MIN_TEXT_LEN = 200
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; daily-news-study/1.0)"}


def is_valid_url(url: str) -> bool:
    """http/https URL인지 검증."""
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def _fetch_response(url: str, timeout: int = 15) -> requests.Response:
    """URL에서 HTTP 응답을 가져온다."""
    logger.info("기사 크롤링 시작: %s", url)
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=timeout)
        resp.raise_for_status()
    except Exception as e:
        logger.warning("크롤링 요청 실패: %s — %s", url, e)
        raise ValueError(f"기사 요청 실패: {e}") from e
    return resp


def _clean_soup(raw_html: str) -> BeautifulSoup:
    """HTML을 파싱하고 불필요한 태그를 제거."""
    soup = BeautifulSoup(raw_html, "lxml")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside"]):
        tag.decompose()
    return soup


def fetch_article_text(url: str, timeout: int = 15) -> str:
    """
    URL에서 기사 본문 텍스트를 추출.

    추출 우선순위:
    1. <article> 태그 내 <p> 태그
    2. main, .article-body 등 시맨틱 태그 내 <p>
    3. 전체 <p> 태그

    Raises:
        ValueError: 본문이 MIN_TEXT_LEN(200자) 미만이거나 요청 실패 시
    """
    resp = _fetch_response(url, timeout)
    soup = _clean_soup(resp.text)
    text = _extract_text(soup)

    if len(text) < MIN_TEXT_LEN:
        logger.warning("본문 추출 실패 (너무 짧음: %d자): %s", len(text), url)
        raise ValueError(f"본문 추출 실패: 텍스트가 너무 짧습니다 ({len(text)}자, 최소 {MIN_TEXT_LEN}자)")

    logger.info("크롤링 성공: %s (%d자)", url, len(text))
    return text


def _extract_text(soup: BeautifulSoup) -> str:
    """우선순위에 따라 본문 텍스트 추출."""
    for selector in ["article", "main", '[class*="article-body"]', '[class*="story-body"]']:
        container = soup.select_one(selector)
        if container:
            paragraphs = container.find_all("p")
            text = "\n".join(p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True))
            if len(text) >= MIN_TEXT_LEN:
                return text

    # fallback: 전체 p 태그
    paragraphs = soup.find_all("p")
    return "\n".join(p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True))


