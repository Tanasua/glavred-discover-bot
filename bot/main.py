"""Цикл: sitemap → нові URL → перевірка → Telegram; паралельно — обробка кнопок."""
import logging
import threading
import time
import xml.etree.ElementTree as ET

import anthropic
import httpx

from . import config, pipeline
from .storage import Store
from .telegram import TG

log = logging.getLogger("bot")
NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def sitemap_urls(url, http) -> list[str]:
    r = http.get(url, headers={"User-Agent": pipeline.UA}, timeout=30)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    return [e.text.strip() for e in root.findall(".//sm:loc", NS) if e.text]


def in_pilot(url, sections):
    return not sections or any(f"/{s}/" in url for s in sections)


def poll_loop(cfg, store, tg, ai, http):
    while True:
        try:
            for u in sitemap_urls(cfg.sitemap_url, http):
                if in_pilot(u, cfg.pilot_sections) and not store.get(u):
                    try:
                        pipeline.check_url(u, cfg, store, tg, ai, http)
                    except Exception:
                        log.exception("check failed: %s", u)
        except Exception:
            log.exception("sitemap failed")
        time.sleep(cfg.poll_seconds)


def updates_loop(cfg, store, tg, ai, http):
    offset = 0
    while True:
        try:
            ups = tg.updates(offset)
        except Exception:
            log.exception("getUpdates failed")
            time.sleep(5)
            continue
        for u in ups:
            offset = u["update_id"] + 1
            try:
                handle(u, cfg, store, tg, ai, http)
            except Exception:
                log.exception("update failed")


def handle(u, cfg, store, tg, ai, http):
    if "callback_query" in u:
        cb = u["callback_query"]
        action, aid = cb["data"].split(":", 1)
        row = store.get_by_id(int(aid))
        uid = cb["from"]["id"]
        if not row:
            tg.answer_callback(cb["id"], "Статтю не знайдено")
            return
        store.react(row["id"], action, uid)
        if action == "fixed":
            tg.answer_callback(cb["id"], "Перевіряю ще раз…")
            pipeline.check_url(row["url"], cfg, store, tg, ai, http)
        elif action == "more":
            tg.answer_callback(cb["id"])
            tg.send(cb["message"]["chat"]["id"], row["full_msg"] or "Розбору нема")
        elif action == "disagree":
            store.set_pending_reason(uid, row["id"])
            tg.answer_callback(cb["id"])
            tg.send(cb["message"]["chat"]["id"], "Напишіть одним повідомленням, з чим не згодні.")
        else:
            tg.answer_callback(cb["id"], "Пропущено")
    elif "message" in u and u["message"].get("text"):
        m = u["message"]
        aid = store.pop_pending_reason(m["from"]["id"])
        if aid:
            store.react(aid, "disagree_reason", m["from"]["id"], m["text"][:1000])
            tg.send(m["chat"]["id"], "Дякую, записав.")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = config.load()
    store = Store(cfg.db_path)
    tg = TG(cfg.tg_token)
    ai = anthropic.Anthropic() if cfg.anthropic_key else None
    if ai is None:
        log.warning("ANTHROPIC_API_KEY порожній — працюю лише на правилах коду")
    http = httpx.Client()
    # SQLite-з'єднання не ділимо між потоками
    threading.Thread(target=poll_loop, args=(cfg, Store(cfg.db_path), tg, ai, httpx.Client()), daemon=True).start()
    updates_loop(cfg, store, tg, ai, http)


if __name__ == "__main__":
    main()
