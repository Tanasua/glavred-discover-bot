import json
import os
from dataclasses import dataclass, field

from dotenv import load_dotenv


@dataclass
class Config:
    tg_token: str
    tg_chat_id: str
    authors: dict = field(default_factory=dict)
    anthropic_key: str = ""
    llm_model: str = "claude-haiku-5-5"
    sitemap_url: str = ""
    pilot_sections: list = field(default_factory=list)
    poll_seconds: int = 300
    silent_score: int = 8
    db_path: str = "bot.db"


def load() -> Config:
    load_dotenv()
    authors = {}
    path = os.getenv("AUTHORS_MAP", "")
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            authors = json.load(f)
    sections = [s.strip() for s in os.getenv("PILOT_SECTIONS", "").split(",") if s.strip()]
    return Config(
        tg_token=os.environ["TELEGRAM_BOT_TOKEN"],
        tg_chat_id=os.environ["TELEGRAM_CHAT_ID"],
        authors=authors,
        anthropic_key=os.getenv("ANTHROPIC_API_KEY", ""),
        llm_model=os.getenv("LLM_MODEL", "claude-haiku-5-5"),
        sitemap_url=os.environ["SITEMAP_URL"],
        pilot_sections=sections,
        poll_seconds=int(os.getenv("POLL_SECONDS", "300")),
        silent_score=int(os.getenv("SILENT_SCORE", "8")),
        db_path=os.getenv("DB_PATH", "bot.db"),
    )
