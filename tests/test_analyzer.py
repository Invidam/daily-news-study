import json
from unittest.mock import patch, call

import analyzer


SAMPLE_ARTICLE = """
The Federal Reserve held interest rates steady on Wednesday, signaling that
policymakers remain cautious about cutting borrowing costs too quickly amid
stubborn inflation. The decision was widely anticipated by markets, but the
accompanying statement and projections offered fresh clues about the central
bank's thinking.
"""

MOCK_SUMMARY = {"summary": "연준이 금리를 동결했습니다.\n인플레이션 우려로 신중한 입장을 유지합니다.\n시장은 이를 예상했으나 추가 단서에 주목합니다."}
MOCK_VOCAB = {
    "vocab": [
        {
            "paragraph": 1,
            "words": [
                {"word": "steady", "meaning": "변동 없이 유지된", "example": "The Fed held rates steady."},
                {"word": "cautious", "meaning": "신중한", "example": "They remain cautious."},
                {"word": "stubborn", "meaning": "완고한, 잘 해결되지 않는", "example": "Stubborn inflation persists."},
                {"word": "anticipated", "meaning": "예상된", "example": "The decision was widely anticipated."},
                {"word": "projections", "meaning": "전망, 예측", "example": "Economic projections were updated."},
            ]
        }
    ]
}
MOCK_GRAMMAR = {
    "grammar": [
        {"point": "held ~ steady", "explanation": "5형식 구조로 '~을 안정적으로 유지하다'", "example": "The Fed held rates steady."},
        {"point": "remain + 형용사", "explanation": "상태 동사로 현재 상태 유지 표현", "example": "They remain cautious."},
        {"point": "passive voice", "explanation": "수동태로 행위의 대상을 강조", "example": "The decision was widely anticipated."},
    ]
}


def _wrap_json_response(data: dict) -> str:
    """claude -p --output-format json 의 실제 출력 형태를 모사."""
    return json.dumps({"result": json.dumps(data)})


@patch("analyzer._call_claude")
def test_analyze_success(mock_claude):
    mock_claude.side_effect = [
        _wrap_json_response(MOCK_SUMMARY),
        _wrap_json_response(MOCK_VOCAB),
        _wrap_json_response(MOCK_GRAMMAR),
    ]

    result = analyzer.analyze(SAMPLE_ARTICLE)

    assert result["error"] is None
    assert "연준" in result["summary"]
    assert len(result["vocab"]) == 1  # 1 paragraph
    assert result["vocab"][0]["paragraph"] == 1
    assert len(result["vocab"][0]["words"]) == 5
    assert result["vocab"][0]["words"][0]["word"] == "steady"
    assert len(result["grammar"]) == 3
    assert result["grammar"][0]["point"] == "held ~ steady"
    assert mock_claude.call_count == 3


@patch("analyzer._call_claude")
def test_analyze_direct_json_response(mock_claude):
    """result 래핑 없이 직접 JSON이 오는 경우도 처리."""
    mock_claude.side_effect = [
        json.dumps(MOCK_SUMMARY),
        json.dumps(MOCK_VOCAB),
        json.dumps(MOCK_GRAMMAR),
    ]

    result = analyzer.analyze(SAMPLE_ARTICLE)

    assert result["error"] is None
    assert result["summary"] is not None
    assert len(result["vocab"]) == 1  # 1 paragraph
    assert len(result["vocab"][0]["words"]) == 5
    assert len(result["grammar"]) == 3


@patch("analyzer._call_claude")
def test_analyze_uses_correct_models(mock_claude):
    """각 단계에서 올바른 모델이 사용되는지 확인."""
    mock_claude.side_effect = [
        _wrap_json_response(MOCK_SUMMARY),
        _wrap_json_response(MOCK_VOCAB),
        _wrap_json_response(MOCK_GRAMMAR),
    ]

    analyzer.analyze(SAMPLE_ARTICLE)

    calls = mock_claude.call_args_list
    assert calls[0][0][1] == "opus"      # summary
    assert calls[1][0][1] == "opus"     # vocab
    assert calls[2][0][1] == "sonnet"    # grammar


@patch("analyzer._call_claude")
def test_analyze_partial_failure_preserves_earlier_results(mock_claude):
    """중간 단계 실패 시 이전 성공 결과는 보존."""
    mock_claude.side_effect = [
        _wrap_json_response(MOCK_SUMMARY),
        RuntimeError("claude -p 실패 (exit 1): error"),
    ]

    result = analyzer.analyze(SAMPLE_ARTICLE)

    assert result["error"] is not None
    assert "연준" in result["summary"]  # summary는 성공했으므로 보존
    assert result["vocab"] is None
    assert result["grammar"] is None


@patch("analyzer._call_claude")
def test_analyze_first_step_failure(mock_claude):
    mock_claude.side_effect = RuntimeError("claude -p 실패 (exit 1): error")

    result = analyzer.analyze(SAMPLE_ARTICLE)

    assert result["error"] is not None
    assert "claude" in result["error"]
    assert result["summary"] is None
    assert result["vocab"] is None


@patch("analyzer.crawler.fetch_article_text")
@patch("analyzer._call_claude")
def test_analyze_from_url_success(mock_claude, mock_crawl):
    mock_crawl.return_value = SAMPLE_ARTICLE
    mock_claude.side_effect = [
        _wrap_json_response(MOCK_SUMMARY),
        _wrap_json_response(MOCK_VOCAB),
        _wrap_json_response(MOCK_GRAMMAR),
    ]

    result = analyzer.analyze_from_url("https://nyt.com/article")

    assert result["error"] is None
    mock_crawl.assert_called_once_with("https://nyt.com/article")
    assert mock_claude.call_count == 3


@patch("analyzer.crawler.fetch_article_text")
def test_analyze_from_url_crawl_failure(mock_crawl):
    mock_crawl.side_effect = ValueError("본문 추출 실패")

    result = analyzer.analyze_from_url("https://nyt.com/paywall")

    assert result["error"] is not None
    assert "본문 추출 실패" in result["error"]