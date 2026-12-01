"""Один виклик LLM на статтю. Відповідь — лише JSON за схемою."""
import json
import logging

import anthropic

from .models import Issue

log = logging.getLogger(__name__)

SYSTEM = (
    "Ти редактор, що перевіряє новину на відповідність вимогам Google Discover. "
    "Оціни: чи виконує текст обіцянку заголовка; чи це переказ одного джерела без власної цінності; "
    "чи анкори посилань відповідають тому, куди ведуть; чи є вода й сторонні вставки. "
    "Не повторюй технічні перевірки (фото, alt, robots) — їх робить код. "
    "Кожна правка — одне речення українською, не довше 90 знаків, конкретна дія для редактора. "
    "Максимум 5 проблем. Якщо все добре — порожній список і високу оцінку."
)

SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "integer"},
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": ["headline", "source", "image", "tech"]},
                    "severity": {"type": "string", "enum": ["high", "medium", "low"]},
                    "fix": {"type": "string"},
                },
                "required": ["category", "severity", "fix"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["score", "issues"],
    "additionalProperties": False,
}

MAX_TEXT_CHARS = 12000


def review(client: anthropic.Anthropic, model: str, h1: str, text: str, links: list) -> tuple[int, list[Issue]] | None:
    """Повертає (оцінка 0-10, проблеми) або None при збої — тоді бот мовчить."""
    if len(text) > MAX_TEXT_CHARS:
        log.warning("text truncated for LLM: %d chars", len(text))
    links_txt = "\n".join(f"- «{t}» → {h}" for t, h in links[:30])
    user = f"ЗАГОЛОВОК: {h1}\n\nТЕКСТ:\n{text[:MAX_TEXT_CHARS]}\n\nПОСИЛАННЯ:\n{links_txt}"
    try:
        resp = client.messages.create(
            model=model,
            max_tokens=2000,
            system=SYSTEM,
            messages=[{"role": "user", "content": user}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        )
    except anthropic.RateLimitError:
        log.warning("LLM rate limited")
        return None
    except anthropic.APIStatusError as e:
        log.error("LLM API error %s: %s", e.status_code, e.message)
        return None
    except anthropic.APIConnectionError:
        log.error("LLM connection error")
        return None
    if resp.stop_reason != "end_turn":
        log.warning("LLM stop_reason=%s", resp.stop_reason)
        return None
    try:
        data = json.loads(next(b.text for b in resp.content if b.type == "text"))
    except (StopIteration, json.JSONDecodeError):
        log.error("LLM returned no valid JSON")
        return None
    score = max(0, min(10, int(data["score"])))
    issues = [Issue(i["category"], i["severity"], i["fix"].strip()) for i in data["issues"][:5]]
    return score, issues
