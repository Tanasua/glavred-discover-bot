"""SQLite: статті, id повідомлень, реакції редакторів. Переживає перезапуск."""
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  url TEXT UNIQUE NOT NULL,
  chat_id TEXT, message_id INTEGER,
  score INTEGER, short_msg TEXT, full_msg TEXT,
  checked_at REAL
);
CREATE TABLE IF NOT EXISTS reactions (
  article_id INTEGER, action TEXT, user_id INTEGER, reason TEXT, at REAL
);
CREATE TABLE IF NOT EXISTS pending_reason (
  user_id INTEGER PRIMARY KEY, article_id INTEGER
);
"""


class Store:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def get(self, url: str):
        return self.db.execute("SELECT * FROM articles WHERE url=?", (url,)).fetchone()

    def get_by_id(self, aid: int):
        return self.db.execute("SELECT * FROM articles WHERE id=?", (aid,)).fetchone()

    def ensure(self, url: str) -> int:
        self.db.execute("INSERT OR IGNORE INTO articles(url) VALUES (?)", (url,))
        self.db.commit()
        return self.get(url)["id"]

    def save_result(self, aid, score, short_msg, full_msg, chat_id=None, message_id=None):
        self.db.execute(
            "UPDATE articles SET score=?, short_msg=?, full_msg=?, checked_at=?,"
            " chat_id=COALESCE(?, chat_id), message_id=COALESCE(?, message_id) WHERE id=?",
            (score, short_msg, full_msg, time.time(), chat_id, message_id, aid),
        )
        self.db.commit()

    def react(self, aid, action, user_id, reason=None):
        self.db.execute("INSERT INTO reactions VALUES (?,?,?,?,?)", (aid, action, user_id, reason, time.time()))
        self.db.commit()

    def set_pending_reason(self, user_id, aid):
        self.db.execute("INSERT OR REPLACE INTO pending_reason VALUES (?,?)", (user_id, aid))
        self.db.commit()

    def pop_pending_reason(self, user_id):
        r = self.db.execute("SELECT article_id FROM pending_reason WHERE user_id=?", (user_id,)).fetchone()
        if r:
            self.db.execute("DELETE FROM pending_reason WHERE user_id=?", (user_id,))
            self.db.commit()
            return r["article_id"]
        return None
