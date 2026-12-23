"""Крок 1: обробити кнопки Telegram, зібрати нові статті, прогнати правила.
Результат: work/pending.json — те, що має оцінити Claude."""
import hashlib
import html
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import httpx

from . import daily, prefilter, replies, rules, settings
from .parser import parse_article
from .telegram import TG

UA = "Mozilla/5.0 (compatible; GlavredDiscoverCheck/0.2)"
NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9",
      "news": "http://www.google.com/schemas/sitemap-news/0.9"}
MAX_TEXT = 8000
LEAD_CHARS = 1500  # скільки тексту порівнювати з чатом у prefilter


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
    _SITEMAP_CACHE[url] = r.content
    root = ET.fromstring(r.content)
    out = []
    for u in root.findall("sm:url", NS):
        loc = u.findtext("sm:loc", default="", namespaces=NS).strip()
        pub = u.findtext("news:news/news:publication_date", default=None, namespaces=NS) \
            or u.findtext("sm:lastmod", default=None, namespaces=NS)
        if loc:
            out.append((loc, _dt(pub)))
    return out


URL_RE = re.compile(r"https?://[^\s<>\"')]+")


def link_titles(text: str, limit: int = 2) -> list[str]:
    """Заголовки сторінок за посиланнями з повідомлення: у посиланні слів теми зазвичай нема,
    а менеджери часто ставлять задачу саме посиланням."""
    out = []
    for url in URL_RE.findall(text or "")[:limit]:
        if "t.me/" in url:
            continue
        try:
            r = httpx.get(url, headers={"User-Agent": UA}, timeout=6, follow_redirects=True)
            m = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', r.text) or \
                re.search(r"<title[^>]*>([^<]+)</title>", r.text)
            if m:
                out.append(html.unescape(m.group(1)).strip()[:200])
        except (httpx.HTTPError, ValueError):
            continue
    return out


def log_chat(m: dict) -> None:
    """Пише повідомлення з робочого чату в work/chat_log.jsonl — з нього Claude визначає,
    хто яку тему взяв (разом із сусідніми повідомленнями та відповідями)."""
    text = m.get("text") or m.get("caption") or ""
    if not text:
        return
    fr, ch = m.get("from") or {}, m.get("chat") or {}
    rec = {"date": m.get("date"), "chat_id": ch.get("id"), "chat": ch.get("title") or ch.get("type"),
           "message_id": m.get("message_id"),
           "user_id": fr.get("id"), "username": fr.get("username"),
           "name": " ".join(x for x in (fr.get("first_name"), fr.get("last_name")) if x),
           "text": text[:2000]}
    rt = m.get("reply_to_message")
    if rt:
        rf = rt.get("from") or {}
        rec["reply_to"] = (rt.get("text") or rt.get("caption") or "")[:300]
        rec["reply_to_id"] = rt.get("message_id")
        rec["reply_to_name"] = " ".join(x for x in (rf.get("first_name"), rf.get("last_name")) if x)
    titles = link_titles(text)
    if titles:
        rec["link_titles"] = titles
    settings.WORK.mkdir(exist_ok=True)
    with settings.CHAT_LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


_SITEMAP_CACHE = {}
HOME_URL = "https://glavred.net/"
_ID = re.compile(r"-(\d{6,})\.html$")


def home_entries(http, newer_than: int):
    """Посилання на статті з головної, яких ще нема в sitemap (sitemap оновлюється із затримкою
    в кілька хвилин). Беремо лише з id новішим за найновіший у sitemap."""
    try:
        r = http.get(HOME_URL, headers={"User-Agent": UA}, timeout=20)
        r.raise_for_status()
    except httpx.HTTPError:
        return []
    out = set()
    for href in re.findall(r'href="(https://glavred\.net/[a-z0-9_-]+/[^"#?]+-\d{6,}\.html)"', r.text):
        m = _ID.search(href)
        if m and int(m.group(1)) > newer_than:
            out.add(href)
    return sorted(out)


def sitemap_titles(url, http):
    """Заголовки з news-sitemap — для частот слів у prefilter (повторно не качаємо)."""
    raw = _SITEMAP_CACHE.get(url)
    if raw is None:
        raw = http.get(url, headers={"User-Agent": UA}, timeout=30).content
    root = ET.fromstring(raw)
    return [t.strip() for t in (u.findtext("news:news/news:title", default="", namespaces=NS)
                                for u in root.findall("sm:url", NS)) if t.strip()]


def _is_ru_user(fr: dict, cfg: dict) -> bool:
    names = {str(x).lstrip("@").lower() for x in cfg.get("ru_editors", [])}
    return str(fr.get("id")) in names or (fr.get("username") or "").lower() in names


def handle_updates(tg, state, log, cfg=None):
    """Повертає множину url, які треба перевірити заново (кнопка «Виправив»)."""
    recheck = set()
    by_key = {v["key"]: u for u, v in state["articles"].items()}
    for upd in tg.updates(state["tg_offset"]):
        state["tg_offset"] = upd["update_id"] + 1
        try:
            _handle_one(upd, tg, state, by_key, recheck, cfg or {})
        except Exception as e:  # одне погане оновлення не має валити весь запуск і зациклювати його
            log(f"update {upd.get('update_id')} пропущено: {type(e).__name__}: {e}")
    log(f"telegram: offset={state['tg_offset']}, recheck={len(recheck)}")
    return recheck


def _handle_one(upd, tg, state, by_key, recheck, cfg):
    """Обробка одного оновлення Telegram: кнопка або повідомлення."""
    if "callback_query" in upd:
        cb = upd["callback_query"]
        action, k = (cb.get("data") or ":").split(":", 1)
        url = by_key.get(k)
        uid = cb["from"]["id"]
        chat = cb["message"]["chat"]["id"]
        if not url:
            tg.answer_callback(cb["id"], "Статтю не знайдено")
            return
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
        if m.get("chat", {}).get("type") != "private" and \
                str(m.get("chat", {}).get("id")) != str(cfg.get("report_chat_id")):
            log_chat(m)  # чат звітності — не робочий, заявок там нема
        private = m.get("chat", {}).get("type") == "private"
        if not m.get("text") and not private:
            return
        url = state["pending_reason"].pop(str(m["from"]["id"]), None) if m.get("text") else None
        if url:
            state["reactions"].append({"url": url, "action": "disagree_reason",
                                       "user": m["from"]["id"], "reason": m["text"][:1000],
                                       "at": time.time()})
            tg.send(m["chat"]["id"], "Дякую, записав.")
        elif private and upd.get("message"):
            # особисте повідомлення боту (текст, стікер, фото) — жартівлива відповідь; на редагування не відповідаємо
            tg.send(m["chat"]["id"], replies.busy_reply(_is_ru_user(m.get("from") or {}, cfg)))


def main():
    log = lambda s: print(s, file=sys.stderr)
    cfg = settings.config()
    state = settings.load_state()
    tg = TG(settings.token())
    http = httpx.Client(follow_redirects=True)

    recheck = handle_updates(tg, state, log, cfg)

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=cfg["max_age_hours"])
    sections = cfg["pilot_sections"]
    todo = list(recheck)
    entries = sitemap_entries(cfg["sitemap_url"], http)
    ids = [int(m.group(1)) for m in (_ID.search(l) for l, _ in entries) if m]
    if ids:
        extra = home_entries(http, max(ids))
        if extra:
            log(f"з головної (ще нема в sitemap): {len(extra)}")
        entries = [(u, None) for u in extra] + entries
    try:
        titles = sitemap_titles(cfg["titles_url"], http)
    except (httpx.HTTPError, ET.ParseError) as e:
        log(f"titles_url недоступний ({e}) — prefilter без частот")
        titles = []
    common = prefilter.common_stems(titles)
    chat = prefilter.load_chat()
    pubs = {}
    for loc, pub in entries:
        if loc in state["articles"] or loc in state.get("seen", {}) or loc in todo:
            continue
        if sections and not any(f"/{s}/" in loc for s in sections):
            continue
        if pub and pub < cutoff:
            continue
        pubs[loc] = pub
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
        cands = prefilter.candidates(a.h1 or a.title, a.text[:LEAD_CHARS], chat, common, cfg.get("managers", []))
        pub = pubs.get(url) or _dt(a.published)
        lag = f"{(now - pub).total_seconds() / 60:.1f} хв" if pub else "?"
        if not cands and url not in recheck:
            # теми ніхто не брав — модель не кличемо, просто запам'ятовуємо
            state.setdefault("seen", {})[url] = time.time()
            log(f"skip (нема в чатах, після виходу {lag}): {a.h1[:70]}")
            continue
        authors = daily.possible_authors(cands, cfg.get("managers", []))
        lim = int(cfg.get("daily_limit", daily.LIMIT))
        if authors and all(daily.already(state, u, limit=lim) for u in authors) and url not in recheck:
            # кожному редактору — не більше daily_limit відгуків за добу; всі можливі автори його вичерпали
            state.setdefault("seen", {})[url] = time.time()
            log(f"skip (усі можливі автори вичерпали денний ліміт): {a.h1[:70]}")
            continue
        log(f"candidate ({len(cands)} розмов, після виходу {lag}): {a.h1[:70]}")
        issues = rules.check(a)
        if len(a.text) > MAX_TEXT:
            log(f"text truncated for review: {url} ({len(a.text)} chars)")
        pending.append({
            "url": url, "key": key(url), "h1": a.h1 or a.title, "ru_url": a.ru_url,
            "published": a.published, "text": a.text[:MAX_TEXT],
            "rule_issues": [i.__dict__ for i in issues],
            "chat_candidates": cands,
        })

    settings.WORK.mkdir(exist_ok=True)
    settings.PENDING_PATH.write_text(json.dumps(pending, ensure_ascii=False, indent=1), encoding="utf-8")
    settings.save_state(state)
    print(f"pending: {len(pending)} → {settings.PENDING_PATH}")


if __name__ == "__main__":
    main()
