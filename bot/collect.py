"""Крок 1: обробити кнопки Telegram, зібрати нові статті, прогнати правила.
Результат: work/pending.json — те, що має оцінити Claude."""
import hashlib
import json
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import httpx

from . import rules, settings
from .parser import parse_article
from .telegram import TG

UA = "Mozilla/5.0 (compatible; GlavredDiscoverCheck/0.2)"
NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9",
      "news": "http://www.google.com/schemas/sitemap-news/0.9"}
MAX_TEXT = 12000


def key(url: str) -> str:
    return hashlib.sha1(url.encode()).hexdigest()[:12]


def _dt(s: str | None):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def sitemap_entries(url, http):
    r = http.get(url, headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    out = []
    for u in root.findall("sm:url", NS):
        loc = u.findtext("sm:loc", default="", namespaces=NS).strip()
        pub = u.findtext("news:news/news:publication_date", default=None, namespaces=NS) \
            or u.findtext("sm:lastmod", default=None, namespaces=NS)
        if loc:
            out.append((loc, _dt(pub)))
    return out


def log_chat(m: dict) -> None:
    """Пише текстове повідомлення з робочого чату в work/chat_log.jsonl — з нього Claude
    визначає, хто з редакторів яку тему взяв."""
    text = m.get("text") or m.get("caption") or ""
    if not text:
        return
    fr, ch = m.get("from") or {}, m.get("chat") or {}
    rec = {"date": m.get("date"), "chat_id": ch.get("id"), "chat": ch.get("title") or ch.get("type"),
           "user_id": fr.get("id"), "username": fr.get("username"),
           "name": " ".join(x for x in (fr.get("first_name"), fr.get("last_name")) if x),
           "text": text[:2000]}
    if m.get("reply_to_message"):
        rec["reply_to"] = (m["reply_to_message"].get("text") or "")[:300]
    settings.WORK.mkdir(exist_ok=True)
    with settings.CHAT_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def handle_updates(tg, state, log):
    """Повертає множину url, які треба перевірити заново (кнопка «Виправив»)."""
    recheck = set()
    by_key = {v["key"]: u for u, v in state["articles"].items()}
    for upd in tg.updates(state["tg_offset"]):
        state["tg_offset"] = upd["update_id"] + 1
        if "callback_query" in upd:
            cb = upd["callback_query"]
            action, k = (cb.get("data") or ":").split(":", 1)
            url = by_key.get(k)
            uid = cb["from"]["id"]
            chat = cb["message"]["chat"]["id"]
            if not url:
                tg.answer_callback(cb["id"], "Статтю не знайдено")
                continue
            state["reactions"].append({"url": url, "action": action, "user": uid, "at": time.time()})
            art = state["articles"][url]
            if action == "fixed":
                recheck.add(url)
                tg.answer_callback(cb["id"], "Перевірю на наступному запуску")
            elif action == "more":
                tg.answer_callback(cb["id"])
                tg.send(chat, art.get("full_msg") or "Розбору нема")
            elif action == "disagree":
                state["pending_reason"][str(uid)] = url
                tg.answer_callback(cb["id"])
                tg.send(chat, "Напишіть одним повідомленням, з чим не згодні.")
            else:
                tg.answer_callback(cb["id"], "Пропущено")
        elif upd.get("message") or upd.get("edited_message"):
            m = upd.get("message") or upd["edited_message"]
            if m.get("chat", {}).get("type") != "private":
                log_chat(m)
            if not m.get("text"):
                continue
            url = state["pending_reason"].pop(str(m["from"]["id"]), None)
            if url:
                state["reactions"].append({"url": url, "action": "disagree_reason",
                                           "user": m["from"]["id"], "reason": m["text"][:1000],
                                           "at": time.time()})
                tg.send(m["chat"]["id"], "Дякую, записав.")
    log(f"telegram: offset={state['tg_offset']}, recheck={len(recheck)}")
    return recheck


def main():
    log = lambda s: print(s, file=sys.stderr)
    cfg = settings.config()
    state = settings.load_state()
    tg = TG(settings.token())
    http = httpx.Client(follow_redirects=True)

    recheck = handle_updates(tg, state, log)

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=cfg["max_age_hours"])
    sections = cfg["pilot_sections"]
    todo = list(recheck)
    for loc, pub in sitemap_entries(cfg["sitemap_url"], http):
        if loc in state["articles"] or loc in state.get("seen", {}) or loc in todo:
            continue
        if sections and not any(f"/{s}/" in loc for s in sections):
            continue
        if pub and pub < cutoff:
            continue
        todo.append(loc)
    todo = todo[: cfg["max_per_run"]]

    pending = []
    for url in todo:
        try:
            r = http.get(url, headers={"User-Agent": UA}, timeout=30)
            r.raise_for_status()
        except httpx.HTTPError as e:
            log(f"skip {url}: {e}")
            continue
        a = parse_article(url, r.text)
        issues = rules.check(a)
        if len(a.text) > MAX_TEXT:
            log(f"text truncated for review: {url} ({len(a.text)} chars)")
        pending.append({
            "url": url, "key": key(url), "h1": a.h1 or a.title, "authors": a.authors,
            "published": a.published, "text": a.text[:MAX_TEXT],
            "links": a.links[:30],
            "rule_issues": [i.__dict__ for i in issues],
        })

    settings.WORK.mkdir(exist_ok=True)
    settings.PENDING_PATH.write_text(json.dumps(pending, ensure_ascii=False, indent=1), encoding="utf-8")
    settings.save_state(state)
    print(f"pending: {len(pending)} → {settings.PENDING_PATH}")


if __name__ == "__main__":
    main()
