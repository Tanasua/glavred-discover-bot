"""Ліміт: кожному редактору — не більше LIMIT (config.daily_limit, типово 2) перших відгуків за добу
(київський календарний день). Економить ліміти моделі: якщо всі можливі автори статті сьогодні вже
вичерпали ліміт, Sonnet не запускаємо."""
from datetime import datetime, timezone

try:
    from zoneinfo import ZoneInfo
    KYIV = ZoneInfo("Europe/Kyiv")
except Exception:  # немає tzdata — грубо UTC+2
    from datetime import timedelta
    KYIV = timezone(timedelta(hours=2))


def today(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(KYIV).date().isoformat()


LIMIT = 2


def _bucket(state: dict, day: str) -> dict:
    d = state.setdefault("daily", {})
    for k in [k for k in d if k != day]:  # учорашні й старші дні не потрібні
        del d[k]
    b = d.setdefault(day, {})
    if isinstance(b, list):  # старий формат: список тих, кому вже писали (= 1 відгук)
        b = d[day] = {u: 1 for u in b}
    return b


def count(state: dict, uid, day: str | None = None) -> int:
    return 0 if uid is None else _bucket(state, day or today()).get(str(uid), 0)


def already(state: dict, uid, day: str | None = None, limit: int = LIMIT) -> bool:
    """Чи вичерпав редактор денний ліміт відгуків."""
    return uid is not None and count(state, uid, day) >= limit


def mark(state: dict, uid, day: str | None = None) -> None:
    if uid is None:
        return
    b = _bucket(state, day or today())
    b[str(uid)] = b.get(str(uid), 0) + 1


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
