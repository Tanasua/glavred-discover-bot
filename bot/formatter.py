"""Збирає повідомлення ≤500 знаків. Довжину контролює код, не LLM."""
from .models import Issue

MAX_LEN = 500
MAX_ITEM = 90
TITLE_MAX = 60


def _short(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def combine_score(llm_score: int | None, rule_issues: list[Issue]) -> int:
    """Оцінка Claude остаточна (вона вже враховує rule_issues); без неї — 10 мінус штрафи коду."""
    if llm_score is not None:
        return max(0, min(10, llm_score))
    base = 10
    penalty = sum(2 if i.severity == "high" else 1 if i.severity == "medium" else 0 for i in rule_issues)
    return max(0, min(10, base - penalty))


def dedupe(issues: list[Issue]) -> list[Issue]:
    seen, out = set(), []
    for i in issues:
        k = i.fix.lower()[:40]
        if k not in seen:
            seen.add(k)
            out.append(i)
    return out


def build(score: int, h1: str, issues: list[Issue], silent_score: int = 8) -> str:
    if score >= silent_score:
        return f"✅ {score}/10, все ок · {_short(h1, TITLE_MAX)}"
    icon = "⚠️" if score >= 5 else "❌"
    msg = f"{icon} {score}/10 · {_short(h1, TITLE_MAX)}"
    n = 0
    for it in sorted(dedupe(issues), key=Issue.sort_key):
        if len(it.fix) > MAX_ITEM:
            continue  # задовгий пункт відкидаємо, не ріжемо
        line = f"\n{n + 1}. {it.fix}"
        if len(msg) + len(line) > MAX_LEN:
            continue  # не влазить — пропускаємо цілком
        msg += line
        n += 1
    return msg
