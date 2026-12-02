"""Дешевий фільтр без моделі: чи могла тему статті взяти людина з робочих чатів.
Мета — щоб Sonnet запускався лише на статтях із хоча б слабким збігом. Віддаємо перевагу
повноті (краще зайвий кандидат, ніж пропущена тема): остаточно вирішує модель."""
import json
import re
import time
from collections import Counter

from . import settings

KEEP_HOURS = 36       # скільки тримати журнал чатів
WINDOW_HOURS = 24     # у якому вікні шукати «взяв тему»
STEM = 5              # грубий стемінг: перші 5 літер (Повалій/Повалий → «повал»)
COMMON_SHARE = 0.04   # основа в ≥4% заголовків sitemap — загальна, не рахуємо
MAX_CANDIDATES = 12

STOP = set("""який яка яке які який котрий цього цьому після через перед також тільки може можуть
буде будуть було були вона воно вони його їхні який когда после через перед также только может
будет были было она оно они этот эта этого этой которые который новини новость новини сьогодні
сегодня заявив заявил стало стала відомо известно розповів рассказал""".split())

WORD = re.compile(r"[A-Za-zА-Яа-яЇїІіЄєҐґ'’-]+")


def stems(text: str) -> set[str]:
    out = set()
    for w in WORD.findall(text or ""):
        w = w.strip("'’-").lower()
        if len(w) >= 4 and w not in STOP:
            out.add(w[:STEM])
    return out


def proper_stems(text: str) -> set[str]:
    """Основи слів з великої літери — імена, назви, топоніми (і перше слово речення: зайвий
    кандидат дешевший за пропущену тему)."""
    out = set()
    for m in re.finditer(r"(?<![\w'’-])([A-ZА-ЯЇІЄҐ][a-zа-яїієґ'’]{3,})", text or ""):
        out.add(m.group(1).lower()[:STEM])
    return out


def common_stems(titles: list[str]) -> set[str]:
    df = Counter(s for t in titles for s in stems(t))
    n = max(len(titles), 1)
    return {s for s, c in df.items() if c / n >= COMMON_SHARE}


def load_chat(now: float | None = None) -> list[dict]:
    """Читає журнал і заодно обрізає його до KEEP_HOURS, щоб не ріс безмежно."""
    p = settings.CHAT_LOG_PATH
    if not p.exists():
        return []
    now = now or time.time()
    recs = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if (r.get("date") or 0) >= now - KEEP_HOURS * 3600:
            recs.append(r)
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
    return [r for r in recs if r["date"] >= now - WINDOW_HOURS * 3600]


THREAD_BEFORE = 10 * 60    # контекст розмови навколо збігу: 10 хв до
THREAD_AFTER = 90 * 60     # і 1,5 год після (хтось відгукується на задачу менеджера)
THREAD_MAX = 20


def _is_manager(r: dict, managers: set[str]) -> bool:
    return str(r.get("user_id")) in managers or (r.get("username") or "").lower() in managers


def _slim(r: dict, managers: set[str], shared: set[str] | None) -> dict:
    out = {k: r[k] for k in ("date", "message_id", "name", "username", "user_id", "text",
                              "reply_to_id", "reply_to_name", "reply_to", "link_titles") if r.get(k)}
    out["time"] = time.strftime("%H:%M", time.gmtime((r.get("date") or 0) + 2 * 3600))  # Київ
    out["manager"] = _is_manager(r, managers)
    if shared:
        out["match_words"] = sorted(shared)
    return out


def candidates(h1: str, lead: str, chat: list[dict], common: set[str], managers=()) -> list[dict]:
    """Розмови з робочих чатів, де могли взяти цю тему. Порожньо → модель не кличемо.

    Збіг шукаємо за змістом повідомлення, відповіді й заголовків сторінок за посиланнями. Далі до кожного
    збігу додаємо сусідні повідомлення того ж чату й відповіді на нього: якщо менеджер кинув задачу,
    автор — той, хто відгукнувся, а це видно лише з контексту.
    Підпис на сайті не враховуємо: він не збігається з реальним автором."""
    managers = {str(m).lstrip("@").lower() for m in managers}
    head = f"{h1} {lead}"
    rare = stems(head) - common
    names = proper_stems(head) - common
    hits = {}
    for r in chat:
        msg = " ".join([r.get("text", ""), r.get("reply_to", "")] + r.get("link_titles", []))
        shared = rare & stems(msg)
        if len(shared) >= 2 or (shared & names):
            hits[id(r)] = shared
    if not hits:
        return []
    threads = {}
    for r in chat:
        if id(r) not in hits:
            continue
        t = threads.setdefault(r.get("chat_id"), {"chat": r.get("chat"), "score": 0, "ids": set(), "hits": []})
        t["score"] = max(t["score"], len(hits[id(r)]))
        t["hits"].append(r)
    out = []
    for cid, t in threads.items():
        lo = min(h["date"] for h in t["hits"]) - THREAD_BEFORE
        hi = max(h["date"] for h in t["hits"]) + THREAD_AFTER
        hit_ids = {h.get("message_id") for h in t["hits"] if h.get("message_id")}
        msgs = [r for r in chat if r.get("chat_id") == cid and (lo <= r["date"] <= hi or r.get("reply_to_id") in hit_ids)]
        if len(msgs) > THREAD_MAX:  # лишаємо збіги й найближчі до них
            first = min(h["date"] for h in t["hits"])
            msgs = sorted(msgs, key=lambda r: (id(r) not in hits, r.get("reply_to_id") not in hit_ids,
                                               abs(r["date"] - first)))[:THREAD_MAX]
        msgs.sort(key=lambda r: r["date"])
        out.append({"chat": t["chat"], "score": t["score"],
                    "messages": [_slim(r, managers, hits.get(id(r))) for r in msgs]})
    out.sort(key=lambda t: t["score"], reverse=True)
    return out[:4]
