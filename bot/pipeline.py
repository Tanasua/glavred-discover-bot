import logging

import httpx

from . import formatter, llm, rules
from .parser import parse_article

log = logging.getLogger(__name__)
UA = "Mozilla/5.0 (compatible; GlavredDiscoverCheck/0.1)"


def fetch(url: str, http: httpx.Client) -> str:
    r = http.get(url, headers={"User-Agent": UA}, follow_redirects=True, timeout=30)
    r.raise_for_status()
    return r.text


def full_report(score, rule_issues, llm_issues, llm_ok) -> str:
    lines = [f"Повний розбір · {score}/10", "", "Код (механічні перевірки):"]
    lines += [f"• [{i.severity}] {i.fix}" for i in rule_issues] or ["• —"]
    lines += ["", "LLM (зміст):"]
    if not llm_ok:
        lines.append("• LLM не відповів, оцінено лише кодом")
    else:
        lines += [f"• [{i.category}/{i.severity}] {i.fix}" for i in llm_issues] or ["• —"]
    return "\n".join(lines)[:4000]


def check_url(url, cfg, store, tg, ai, http):
    html = fetch(url, http)
    art = parse_article(url, html)
    rule_issues = rules.check(art)
    res = llm.review(ai, cfg.llm_model, art.h1 or art.title, art.text, art.links) if ai else None
    llm_score, llm_issues = res if res else (None, [])
    score = formatter.combine_score(llm_score, rule_issues)
    short = formatter.build(score, art.h1 or art.title, rule_issues + llm_issues, cfg.silent_score)
    full = full_report(score, rule_issues, llm_issues, res is not None)

    aid = store.ensure(url)
    row = store.get_by_id(aid)
    markup = tg.keyboard(aid, url)
    if row["message_id"]:
        tg.edit(row["chat_id"], row["message_id"], short, markup)  # повторна перевірка оновлює те саме
        store.save_result(aid, score, short, full)
        return
    chat_id = cfg.tg_chat_id
    for name in art.authors:
        if name in cfg.authors:
            chat_id = cfg.authors[name]
            break
    msg = tg.send(chat_id, short, markup)
    store.save_result(aid, score, short, full, str(chat_id), msg["message_id"])
    log.info("checked %s → %s/10", url, score)
