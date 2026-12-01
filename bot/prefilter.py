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


_TR = dict(zip("абвгґдеєжзиіїйклмнопрстуфхцчшщьюяыэё",
               ["a","b","v","h","g","d","e","ie","zh","z","y","i","i","i","k","l","m","n","o","p","r",
                "s","t","u","f","kh","ts","ch","sh","shch","","iu","ia","y","e","e"]))


def _latin(name: str) -> str:
    """Грубий транслит, щоб «Olena» з Telegram збігалася з «Олена Кюпелі» з байлайну."""
    s = "".join(_TR.get(ch, ch) for ch in (name or "").lower())
    return s.replace("g", "h").replace("x", "ks").replace("w", "v")


def same_person(chat_name: str, byline: str) -> bool:
    """Ім'я з чату й ім'я з байлайну — та сама людина? Порівнюємо перші 4 літери імені (латиницею),
    а якщо в чаті є прізвище — то й його. Хибні збіги допустимі: остаточно вирішує модель."""
    c, b = _latin(chat_name).split(), _latin(byline).split()
    if not c or not b or len(c[0]) < 3:
        return False
    if c[0][:4] != b[0][:4]:
        return False
    return len(c) < 2 or len(b) < 2 or len(c[1]) < 3 or c[1][:4] == b[1][:4]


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


def candidates(h1: str, lead: str, authors: list[str], chat: list[dict], common: set[str]) -> list[dict]:
    """Повідомлення з чату, що можуть означати «цю тему взяв я». Порожньо → модель не кличемо."""
    head = f"{h1} {lead}"
    rare = stems(head) - common
    names = proper_stems(head) - common
    out = []
    for r in chat:
        msg = f"{r.get('text', '')} {r.get('reply_to', '')}"
        shared = rare & stems(msg)
        # Автор статті писав у чаті за добу: віддаємо його повідомлення моделі навіть без спільних слів,
        # бо тему часто описують зовсім іншими словами, ніж потім заголовок.
        by_author = any(same_person(r.get("name", ""), a) for a in authors)
        if len(shared) >= 2 or (shared & names) or by_author:
            out.append({**r, "shared": sorted(shared), "by_byline_author": by_author})
    out.sort(key=lambda r: (len(r["shared"]), r["by_byline_author"]), reverse=True)
    return out[:MAX_CANDIDATES]
