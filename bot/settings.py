"""Налаштування. Секрет лише один — TELEGRAM_BOT_TOKEN у змінних середовища."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE_PATH = ROOT / "state" / "state.json"
CONFIG_PATH = ROOT / "config.json"
WORK = ROOT / "work"
PENDING_PATH = WORK / "pending.json"
REVIEWS_PATH = WORK / "reviews.json"
CHAT_LOG_PATH = WORK / "chat_log.jsonl"


def token() -> str:
    t = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not t:
        raise SystemExit("TELEGRAM_BOT_TOKEN не задано у змінних середовища")
    return t


def config() -> dict:
    cfg = {
        "sitemap_url": "https://glavred.net/sitemap.last.news.xml",  # повніший і свіжіший
        "titles_url": "https://glavred.net/sitemap_google.last.news.xml",  # заголовки для prefilter
        "draft": True,                # True: усе в chat_id; False: особисто редактору, що заявив тему
        "chat_id": "",                # адресат у режимі чернетки
        "report_chat_id": "",         # копія кожного повідомлення для звітності
        "authors": {},
        "ru_editors": [],
        "managers": [],               # username / telegram id: їхні повідомлення — задачі, а не заявки             # username / telegram id: пишемо російською, «На сайт» → glavred.info                # "Ім'я Прізвище": telegram_id
        "pilot_sections": ["lifehack"],
        "max_age_hours": 3,           # нові = опубліковані не раніше
        "max_per_run": 25,
        "silent_score": 8,
    }
    if CONFIG_PATH.exists():
        cfg.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
    return cfg


def load_state() -> dict:
    if STATE_PATH.exists():
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    return {"tg_offset": 0, "articles": {}, "pending_reason": {}, "reactions": []}


def save_state(s: dict) -> None:
    STATE_PATH.parent.mkdir(exist_ok=True)
    STATE_PATH.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
