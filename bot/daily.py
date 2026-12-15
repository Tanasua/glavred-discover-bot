"""Ліміт: кожному редактору — лише перший відгук за добу (київський календарний день).
Економить ліміти моделі: якщо всім можливим авторам статті сьогодні вже писали, Sonnet не запускаємо."""
from datetime import datetime, timezone

try:
    from zoneinfo import ZoneInfo
    KYIV = ZoneInfo("Europe/Kyiv")
except Exception:  # немає tzdata — грубо UTC+2
    from datetime import timedelta
    KYIV = timezone(timedelta(hours=2))


def today(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(KYIV).date().isoformat()


def _bucket(state: dict, day: str) -> list:
    d = state.setdefault("daily", {})
    for k in [k for k in d if k != day]:  # учорашні й старші дні не потрібні
        del d[k]
    return d.setdefault(day, [])


def already(state: dict, uid, day: str | None = None) -> bool:
    return uid is not None and str(uid) in _bucket(state, day or today())


def mark(state: dict, uid, day: str | None = None) -> None:
    if uid is None:
        return
    b = _bucket(state, day or today())
    if str(uid) not in b:
        b.append(str(uid))


def possible_authors(threads: list[dict], managers=()) -> set[str]:
    """Хто з розмов міг написати статтю: усі не-менеджери, плюс менеджери, чиє повідомлення збіглося зі
    статтею (могли взяти тему собі). Остаточно автора визначає модель; тут — лише щоб не кликати її марно."""
    managers = {str(m).lstrip("@").lower() for m in managers}
    out = set()
    for t in threads:
        for m in t.get("messages", []):
            uid = m.get("user_id")
            if uid is None:
                continue
            is_mgr = m.get("manager") or str(uid) in managers or (m.get("username") or "").lower() in managers
            if not is_mgr or m.get("match_words"):
                out.add(str(uid))
    return out
