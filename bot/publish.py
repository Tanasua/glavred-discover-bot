"""Крок 3: взяти оцінки Claude з work/reviews.json, зібрати повідомлення ≤500 знаків,
надіслати/оновити в Telegram, записати стан."""
import json
import sys
import time

from . import formatter, settings
from .models import Issue
from .telegram import TG

CATS = {"headline", "source", "image", "tech"}
SEVS = {"high", "medium", "low"}


def validate(rev: dict) -> tuple[int, list[Issue]]:
    score = int(rev["score"])
    if not 0 <= score <= 10:
        raise ValueError(f"score {score} поза 0..10")
    issues = []
    for i in rev.get("issues", [])[:5]:
        if i["category"] not in CATS or i["severity"] not in SEVS:
            raise ValueError(f"погана категорія/severity: {i}")
        issues.append(Issue(i["category"], i["severity"], i["fix"].strip()))
    return score, issues


def full_report(score, rule_issues, llm_issues):
    lines = [f"Повний розбір · {score}/10", "", "Код (механічні перевірки):"]
    lines += [f"• [{i.severity}] {i.fix}" for i in rule_issues] or ["• —"]
    lines += ["", "Claude (зміст):"]
    lines += [f"• [{i.category}/{i.severity}] {i.fix}" for i in llm_issues] or ["• —"]
    return "\n".join(lines)[:4000]


def main():
    cfg = settings.config()
    state = settings.load_state()
    tg = TG(settings.token())
    pending = json.loads(settings.PENDING_PATH.read_text(encoding="utf-8"))
    reviews = json.loads(settings.REVIEWS_PATH.read_text(encoding="utf-8")) if settings.REVIEWS_PATH.exists() else {}
    sent = errors = 0
    for p in pending:
        url = p["url"]
        rule_issues = [Issue(**i) for i in p["rule_issues"]]
        rev = reviews.get(url)
        try:
            llm_score, llm_issues = validate(rev) if rev else (None, [])
        except (KeyError, ValueError, TypeError) as e:
            print(f"bad review for {url}: {e}", file=sys.stderr)
            llm_score, llm_issues = None, []
        if rev is None:
            print(f"no review for {url} — оцінка лише кодом", file=sys.stderr)
        score = formatter.combine_score(llm_score, rule_issues)
        short = formatter.build(score, p["h1"], rule_issues + llm_issues, cfg["silent_score"])
        full = full_report(score, rule_issues, llm_issues)
        art = state["articles"].get(url, {"key": p["key"]})
        markup = TG.keyboard(p["key"], url)
        try:
            if art.get("message_id"):
                tg.edit(art["chat_id"], art["message_id"], short, markup)
            else:
                chat = next((cfg["authors"][a] for a in p["authors"] if a in cfg["authors"]), cfg["chat_id"])
                if not chat:
                    raise SystemExit("config.json: chat_id порожній")
                msg = tg.send(chat, short, markup)
                art.update(chat_id=chat, message_id=msg["message_id"])
            sent += 1
        except RuntimeError as e:
            print(f"telegram error {url}: {e}", file=sys.stderr)
            errors += 1
            continue
        art.update(score=score, short_msg=short, full_msg=full, checked_at=time.time(),
                   by_claude=rev is not None)
        state["articles"][url] = art
    cutoff = time.time() - 30 * 86400  # стан не росте безмежно
    state["articles"] = {u: a for u, a in state["articles"].items() if a.get("checked_at", time.time()) > cutoff}
    settings.save_state(state)
    print(f"sent/updated: {sent}, errors: {errors}")


if __name__ == "__main__":
    main()
