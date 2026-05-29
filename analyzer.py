import json
import subprocess

import crawler
from logger import get_logger

logger = get_logger(__name__)

SYSTEM_PROMPT = "You are an English learning assistant. Respond only with valid JSON. No markdown, no explanation."

SUMMARY_PROMPT = """Summarize the following English news article in Korean for a Korean learner at upper-intermediate to advanced level (B2~C1, 수능/TOEFL level).

Requirements:
- 5~7 sentences covering the key points, background context, and significance of the article.
- Include domain-specific context that helps the reader understand WHY this matters.
- Use clear, natural Korean. Avoid overly literal translation.

Article:
{text}

Return this exact JSON structure:
{{
  "summary": "5~7문장 한국어 요약 (\\n으로 구분)"
}}"""

VOCAB_PROMPT = """Analyze the following English news article PARAGRAPH BY PARAGRAPH for a Korean learner at upper-intermediate to advanced level (B2~C1, 수능/TOEFL level).

Instructions:
1. Split the article into paragraphs (separated by blank lines).
2. For EACH paragraph, identify ALL words/phrases that a B2~C1 Korean learner would need to look up to fully understand the paragraph.
3. Then, considering the ENTIRE article's argument and narrative, rank each paragraph's words by how critical they are for understanding the article as a whole — not just the individual sentence.
4. Return the TOP 5 per paragraph, ordered by article-level importance (if a paragraph has fewer than 5 difficult words, return as many as there are).

Selection criteria:
- Words/phrases WITHOUT WHICH the reader CANNOT parse or understand the sentence they appear in.
- Prioritize: context-dependent meanings (common words used in uncommon ways), domain-specific jargon, idiomatic expressions, phrasal verbs with non-obvious meanings, and multi-word collocations.
- A word that unlocks the article's MAIN ARGUMENT or a KEY TURNING POINT should rank higher than a word in a minor detail.
- SKIP truly basic words (said, government, country, important, issue, president, etc.) and proper nouns (names, places, organizations).

Article:
{text}

Return this exact JSON structure:
{{
  "vocab": [
    {{
      "paragraph": 1,
      "words": [
        {{"word": "영단어/표현", "meaning": "이 문맥에서의 한국어 뜻", "example": "해당 단어가 포함된 기사 원문 문장 (정확히 발췌)"}},
        {{"word": "영단어/표현", "meaning": "이 문맥에서의 한국어 뜻", "example": "해당 단어가 포함된 기사 원문 문장 (정확히 발췌)"}}
      ]
    }},
    {{
      "paragraph": 2,
      "words": [
        {{"word": "영단어/표현", "meaning": "이 문맥에서의 한국어 뜻", "example": "해당 단어가 포함된 기사 원문 문장 (정확히 발췌)"}}
      ]
    }}
  ]
}}"""

GRAMMAR_PROMPT = """Identify 3 grammar/syntax patterns worth learning from the following English news article for a Korean learner at upper-intermediate to advanced level (B2~C1, 수능/TOEFL level).

Requirements:
- Pick patterns that are KEY to parsing the article's complex sentences — not simple ones the reader already knows.
- Focus on structures commonly found in news/academic writing: inverted sentences, reduced clauses, appositives, subjunctive, complex noun phrases, etc.
- Explain how each pattern differs from Korean sentence structure or why it causes confusion for Korean speakers.
- Each example must be the EXACT sentence from the article.

Article:
{text}

Return this exact JSON structure:
{{
  "grammar": [
    {{"point": "문법/구문 포인트 (영어)", "explanation": "한국어 설명", "example": "기사에서 발췌한 예문 (영어)"}},
    {{"point": "문법/구문 포인트 (영어)", "explanation": "한국어 설명", "example": "기사에서 발췌한 예문 (영어)"}},
    {{"point": "문법/구문 포인트 (영어)", "explanation": "한국어 설명", "example": "기사에서 발췌한 예문 (영어)"}}
  ]
}}"""

# (prompt_template, model, result_key)
_STEPS = [
    (SUMMARY_PROMPT, "opus", "summary"),
    (VOCAB_PROMPT, "opus", "vocab"),
    (GRAMMAR_PROMPT, "sonnet", "grammar"),
]


def _call_claude(prompt: str, model: str) -> str:
    """claude -p 로 프롬프트를 전달하고 JSON 응답을 반환."""
    result = subprocess.run(
        [
            "claude", "-p",
            "--model", model,
            "--output-format", "json",
            "--system-prompt", SYSTEM_PROMPT,
        ],
        input=prompt,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise RuntimeError(f"claude -p 실패 (exit {result.returncode}): {detail}")
    return result.stdout.strip()


def _strip_markdown_fences(text: str) -> str:
    """마크다운 코드블록(```json ... ```)을 제거."""
    s = text.strip()
    if s.startswith("```"):
        first_newline = s.index("\n")
        s = s[first_newline + 1:]
    if s.endswith("```"):
        s = s[:-3]
    return s.strip()


def _parse_response(text: str) -> dict:
    """claude -p --output-format json 응답을 파싱."""
    logger.debug("raw response (%d chars): %s", len(text), text[:500])
    outer = json.loads(text)
    if isinstance(outer, dict) and "result" in outer:
        inner = outer["result"]
        logger.debug("inner result (%d chars): %s", len(inner), inner[:500])
        inner = _strip_markdown_fences(inner)
        return json.loads(inner)
    return outer


def analyze(text: str) -> dict:
    """
    뉴스 텍스트를 Claude로 분석. 3단계 순차 호출:
      1) summary (opus)
      2) vocab (sonnet)
      3) grammar (sonnet)

    Returns:
        {
            "summary": str,
            "vocab": list[dict],          # [{word, meaning, example}]
            "grammar": list[dict],        # [{point, explanation, example}]
            "error": str | None
        }
    """
    logger.info("Claude 분석 시작 (%d자)", len(text))
    result = {"summary": None, "vocab": None, "grammar": None, "error": None}
    try:
        for prompt_template, model, key in _STEPS:
            logger.info("Claude %s 호출 (model=%s)", key, model)
            prompt = prompt_template.format(text=text)
            response_text = _call_claude(prompt, model)
            parsed = _parse_response(response_text)
            result[key] = parsed[key]
            logger.info("Claude %s 완료", key)

        logger.info("Claude 분석 완료: vocab=%d grammar=%d",
                    len(result.get("vocab") or []),
                    len(result.get("grammar") or []))
        return result
    except Exception as e:
        logger.error("Claude 분석 실패: %s", e)
        result["error"] = str(e)
        return result


def analyze_from_url(url: str) -> dict:
    """
    URL을 크롤링해 기사 본문을 가져온 뒤 analyze() 실행.
    크롤링 실패 시 error 포함 dict 반환.
    """
    logger.info("URL 분석 시작: %s", url)
    try:
        text = crawler.fetch_article_text(url)
        return analyze(text)
    except Exception as e:
        logger.error("URL 분석 실패: %s — %s", url, e)
        return {
            "summary": None,
            "vocab": None,
            "grammar": None,
            "error": str(e),
        }