from unittest.mock import MagicMock, patch

import pytest

from crawler import fetch_article_text, is_valid_url

SAMPLE_HTML = """
<html><body>
<article>
  <p>The Federal Reserve held interest rates steady on Wednesday.</p>
  <p>Policymakers remain cautious about cutting borrowing costs too quickly amid stubborn inflation.</p>
  <p>The decision was widely anticipated by markets.</p>
  <p>Fresh clues about the central bank thinking were offered in the statement.</p>
  <p>Economists expect another pause at the next meeting in May.</p>
  <p>Officials cited ongoing uncertainty about the labor market outlook.</p>
</article>
</body></html>
"""


@patch("crawler.requests.get")
def test_fetch_article_text_success(mock_get):
    mock_resp = MagicMock()
    mock_resp.text = SAMPLE_HTML
    mock_resp.raise_for_status = MagicMock()
    mock_get.return_value = mock_resp

    text = fetch_article_text("https://nyt.com/article")
    assert "Federal Reserve" in text
    assert len(text) >= 200


@patch("crawler.requests.get")
def test_fetch_article_text_too_short_raises(mock_get):
    mock_resp = MagicMock()
    mock_resp.text = "<html><body><article><p>Too short.</p></article></body></html>"
    mock_resp.raise_for_status = MagicMock()
    mock_get.return_value = mock_resp

    with pytest.raises(ValueError, match="너무 짧습니다"):
        fetch_article_text("https://nyt.com/short")


@patch("crawler.requests.get")
def test_fetch_article_text_request_error_raises(mock_get):
    mock_get.side_effect = Exception("Connection refused")

    with pytest.raises(ValueError, match="기사 요청 실패"):
        fetch_article_text("https://nyt.com/fail")


def test_is_valid_url_https():
    assert is_valid_url("https://www.nytimes.com/2026/03/07/briefing/hanging-up.html") is True


def test_is_valid_url_http():
    assert is_valid_url("http://example.com") is True


def test_is_valid_url_plain_text():
    assert is_valid_url("just some text") is False


def test_is_valid_url_ftp():
    assert is_valid_url("ftp://files.example.com") is False


def test_is_valid_url_no_scheme():
    assert is_valid_url("www.nytimes.com") is False


