"""Крок 3: взяти оцінки Claude з work/reviews.json, зібрати повідомлення ≤500 знаків,
надіслати/оновити в Telegram, записати стан."""
import html
import json
import os
import re
import sys
import time

from . import daily, formatter, settings
from .models import Issue
from .telegram import TG

CATS = {"headline", "source", "image", "tech"}
MAX_HUMAN = 1200
ADMIN_URL = "https://cms.glavred.info/admin/mapping/post/{id}/edit"  # «людське» повідомлення від Claude: довжину все одно обрізає код
SEVS = {"high", "medium", "low"}


def validate(rev: dict) -> tuple[int, list[Issue]]:
    score = int(rev["score"])
    if not 0 <= score <= 10:
        raise ValueError(f"score {score} поза 0..10")
    issues = []
    for i in rev.get("issues", [])[:5]:
        if i["category"] not in CATS or i["severity"] not in SEVS:
            raise ValueError(f"погана категорія/severity: {i}")
        issues.append(Issue(i["category"], i["severity"], i["fix"].strip()))
    return score, issues


def post_id(url: str) -> str | None:
    """ID новини — число перед .html у посиланні на сайті."""
    m = re.search(r"-(\d+)\.html(?:$|[?#])", url)
    return m.group(1) if m else None


def ru_url(url: str, known: str = "") -> str:
    """Російська версія: з hreflang="ru", інакше той самий шлях на glavred.info."""
    return known or re.sub(r"glavred\.net(?=/|$)", "glavred.info", url, count=1)


def is_ru_editor(match: dict | None, cfg: dict) -> bool:
    if not match:
        return False
    names = {str(x).lstrip("@").lower() for x in cfg.get("ru_editors", [])}
    return any(str(match.get(k) or "").lstrip("@").lower() in names
               for k in ("username", "user_id", "editor") if match.get(k))


def buttons(url: str, known_ru: str, match: dict | None, cfg: dict):
    site = ru_url(url, known_ru) if is_ru_editor(match, cfg) else url
    pid = post_id(url)
    return TG.keyboard(site, ADMIN_URL.format(id=pid) if pid else None)


def recipient(match: dict | None, cfg: dict):
    """Кому надсилати: у чернетці — cfg.chat_id; інакше — особисто тому, хто заявив тему в чаті."""
    if cfg.get("draft", True):
        return cfg.get("chat_id") or None
    uid = (match or {}).get("user_id")
    return uid if isinstance(uid, int) and uid > 0 else None


def report_header(match: dict | None, note: str, mode: str | None) -> str:
    """Рядок над копією в чаті звітності: кому й звідки заявка."""
    m = match or {}
    who = m.get("editor") or "?"
    if m.get("username"):
        who += f" (@{m['username']})"
    head = f"→ {who}, чат «{m.get('chat') or '?'}»"
    if note:
        head += f"\n⚠️ {note}"
    head = html.escape(head, quote=False) if mode == "HTML" else head
    return head + "\n\n"


CAPTION_MAX = 1024  # ліміт підпису до фото в Telegram (видимі символи, без HTML-тегів)


def deliver(tg, chat, text, markup, mode, screenshot=None):
    """Надсилає рецензію. Є скрін → фото з текстом у підписі; задовгий текст → фото окремо, текст одразу
    після (кнопки — під текстом). Немає скріна або фото не пішло → як раніше, лише текст.
    Повертає повідомлення, що несе текст і кнопки."""
    if screenshot and os.path.isfile(screenshot):
        try:
            if len(TG._plain(text) if mode else text) <= CAPTION_MAX:
                return tg.send_photo(chat, screenshot, text, markup, parse_mode=mode)
            tg.send_photo(chat, screenshot)
        except RuntimeError as e:
            print(f"фото не надіслано ({chat}): {e} — шлю лише текст", file=sys.stderr)
    elif screenshot:
        print(f"скрін не знайдено: {screenshot} — шлю лише текст", file=sys.stderr)
    return tg.send(chat, text, markup, parse_mode=mode)


def human_message(rev: dict | None) -> str | None:
    """Готовий розмовний текст від Claude (без заголовків — їх додає to_html окремим блоком)."""
    msg = (rev or {}).get("message")
    if not isinstance(msg, str) or not msg.strip():
        return None
    msg = msg.strip()
    return msg if len(msg) <= MAX_HUMAN else msg[: MAX_HUMAN - 1].rstrip() + "…"


def _inline(s: str) -> str:
    """Екранує HTML і перетворює **жирний** та __курсив__ на теги Telegram (лише парні маркери)."""
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s, flags=re.S)
    s = re.sub(r"__(.+?)__", r"<i>\1</i>", s, flags=re.S)
    return s


def fetch_h1(url: str) -> str:
    """Заголовок H1 зі сторінки (для російськомовних — з glavred.info). Порожньо, якщо не вдалося."""
    import httpx
    from .collect import UA
    from .parser import parse_article
    try:
        r = httpx.get(url, headers={"User-Agent": UA}, timeout=20, follow_redirects=True)
        r.raise_for_status()
        return parse_article(url, r.text).h1.strip()
    except Exception as e:  # заголовок — прикраса, через нього повідомлення не губимо
        print(f"h1 не отримано з {url}: {e}", file=sys.stderr)
        return ""


def current_title(p: dict, ru: bool, fetch=fetch_h1) -> str:
    """Чинний заголовок статті: українська версія з pending, російська — з домену info."""
    if ru:
        return fetch(ru_url(p["url"], p.get("ru_url", ""))) or p.get("h1", "")
    return p.get("h1", "")


def score_line(score: int, ru: bool = False) -> str:
    label = "Оценка соответствия Discover" if ru else "Оцінка відповідності Discover"
    return f"<b>{label}: {score}/10</b>"


def to_html(msg: str, headlines: list[str], ru: bool = False, score: int | None = None, title: str = "") -> str:
    """Повідомлення для Telegram (parse_mode=HTML): чинний заголовок, оцінка, абзаци з тексту Claude,
    блок варіантів заголовка."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", msg) if p.strip()]
    out = "\n\n".join(_inline(p) for p in paras)
    if score is not None:
        out = score_line(score, ru) + "\n\n" + out
    if title:
        out = html.escape(title, quote=False) + "\n" + out
    if headlines:
        title = "Варианты заголовка:" if ru else "Варіанти заголовка:"
        out += f"\n\n<b>{title}</b>\n" + "\n".join(f"• {html.escape(h, quote=False)}" for h in headlines)
    return out


def full_report(score, rule_issues, llm_issues, headlines=()):
    lines = [f"Оцінка відповідності Discover: {score}/10", "", "Код (механічні перевірки):"]
    lines += [f"• [{i.severity}] {i.fix}" for i in rule_issues] or ["• —"]
    lines += ["", "Claude (зміст):"]
    lines += [f"• [{i.category}/{i.severity}] {i.fix}" for i in llm_issues] or ["• —"]
    if headlines:
        lines += ["", "Варіанти заголовка:"] + [f"• {h}" for h in headlines]
    return "\n".join(lines)[:4000]


def main():
    cfg = settings.config()
    state = settings.load_state()
    tg = TG(settings.token())
    pending = json.loads(settings.PENDING_PATH.read_text(encoding="utf-8"))
    reviews = json.loads(settings.REVIEWS_PATH.read_text(encoding="utf-8")) if settings.REVIEWS_PATH.exists() else {}
    sent = errors = 0
    for p in pending:
        url = p["url"]
        rule_issues = [Issue(**i) for i in p["rule_issues"]]
        rev = reviews.get(url)
        if rev is not None and rev.get("match") is None and "match" in rev:
            # Claude не знайшов цієї теми серед узятих у робочих чатах — не пишемо, лише запам'ятовуємо
            state.setdefault("seen", {})[url] = time.time()
            continue
        editor_uid = ((rev or {}).get("match") or {}).get("user_id")
        if editor_uid is not None and daily.already(state, editor_uid, limit=int(cfg.get("daily_limit", daily.LIMIT))):
            # ліміт: цей редактор сьогодні вже отримав daily_limit відгуків — не надсилаємо
            state.setdefault("seen", {})[url] = time.time()
            print(f"skip {url}: редактору {editor_uid} вичерпав денний ліміт", file=sys.stderr)
            continue
        try:
            llm_score, llm_issues = validate(rev) if rev else (None, [])
        except (KeyError, ValueError, TypeError) as e:
            print(f"bad review for {url}: {e}", file=sys.stderr)
            llm_score, llm_issues = None, []
        if rev is None:
            print(f"no review for {url} — оцінка лише кодом", file=sys.stderr)
        score = formatter.combine_score(llm_score, rule_issues)
        headlines = [h.strip() for h in (rev or {}).get("headlines", []) if isinstance(h, str) and h.strip()][:2]
        human = human_message(rev)
        match = (rev or {}).get("match")
        if human:
            ru = is_ru_editor(match, cfg)
            short, mode = to_html(human, headlines, ru, score, current_title(p, ru)), "HTML"
        else:
            short, mode = formatter.build(score, p["h1"], rule_issues + llm_issues, cfg["silent_score"]), None
        full = full_report(score, rule_issues, llm_issues, headlines)
        art = state["articles"].get(url, {"key": p["key"]})
        markup = buttons(url, p.get("ru_url", ""), match, cfg)
        target = recipient(match, cfg)
        shot = (rev or {}).get("screenshot") if isinstance((rev or {}).get("screenshot"), str) else None
        delivered, note = False, ""
        if target is None:
            note = "не доставлено: невідомий Telegram ID редактора"
        else:
            try:
                msg = deliver(tg, target, short, markup, mode, shot)
                art.update(chat_id=target, message_id=msg["message_id"])
                delivered = True
                sent += 1
            except RuntimeError as e:
                note = f"не доставлено: {e}"
                if "initiate" in str(e) or "chat not found" in str(e) or "blocked" in str(e):
                    note = "не доставлено: редактор не натиснув Start у боті"
                print(f"telegram error {url} → {target}: {e}", file=sys.stderr)
                errors += 1
        # копія для звітності — завжди, навіть якщо редактору не доставлено
        if cfg.get("report_chat_id"):
            try:
                deliver(tg, cfg["report_chat_id"], report_header(match, note, mode) + short, markup, mode, shot)
            except RuntimeError as e:
                print(f"report copy error {url}: {e}", file=sys.stderr)
        art["delivered"] = delivered
        daily.mark(state, editor_uid)  # рахуємо й недоставлене: відгук уже згенеровано
        art.update(score=score, short_msg=short, full_msg=full, checked_at=time.time(),
                   by_claude=rev is not None, match=(rev or {}).get("match"))
        state["articles"][url] = art
    cutoff = time.time() - 30 * 86400  # стан не росте безмежно
    state["articles"] = {u: a for u, a in state["articles"].items() if a.get("checked_at", time.time()) > cutoff}
    state["seen"] = {u: t for u, t in state.get("seen", {}).items() if t > time.time() - 2 * 86400}
    settings.save_state(state)
    shots = settings.WORK / "shots"  # скріни потрібні лише для відправки — старші за добу прибираємо
    if shots.is_dir():
        for f in shots.glob("*.png"):
            if f.stat().st_mtime < time.time() - 86400:
                f.unlink(missing_ok=True)
    # черга оброблена — watch.sh може запускати наступний collect
    settings.PENDING_PATH.unlink(missing_ok=True)
    settings.REVIEWS_PATH.unlink(missing_ok=True)
    print(f"sent/updated: {sent}, errors: {errors}")


if __name__ == "__main__":
    main()
