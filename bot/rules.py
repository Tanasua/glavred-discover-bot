"""Механічні перевірки кодом — дешево і детерміновано."""
import re
from collections import Counter
from datetime import datetime

from .models import Article, Issue

TRIGGERS = [
    r"несподіван", r"неожидан", r"скандал", r"шок", r"сенсаці",
    r"за\s*1\s*секунд", r"за\s*одну\s*секунд", r"за\s*кілька\s*хвилин", r"за\s*несколько\s*минут",
]
H1_MAX = 110
IMG_MIN_WIDTH = 1200
IMG_FOLDER_RE = re.compile(r"/(20\d\d)_(\d\d)/")
NUM_RE = re.compile(r"\d[\d\s]*[\d]|\d")


def _pub_ym(a: Article):
    try:
        d = datetime.fromisoformat(a.published.replace("Z", "+00:00"))
        return d.year, d.month
    except (ValueError, AttributeError):
        return None


def check(a: Article) -> list[Issue]:
    issues: list[Issue] = []
    h = a.h1 or a.title
    low = h.lower()

    for t in TRIGGERS:
        m = re.search(t + r"\w*", low)
        if m:
            issues.append(Issue("headline", "high",
                f"«{h[m.start():m.end()].strip()}» у заголовку — перевірити, чи текст це виконує."))
            break

    if len(a.h1) > H1_MAX:
        issues.append(Issue("headline", "medium", f"H1 {len(a.h1)} знаків — скоротити до {H1_MAX}."))

    pub = _pub_ym(a)
    if pub and str(pub[0]) in a.h1 and str(pub[0]) not in a.title:
        issues.append(Issue("tech", "low", f"Рік {pub[0]} є в H1, але не в title — додати."))

    # цифри із заголовка, яких нема в тексті
    text_norm = a.text.replace(" ", " ").replace(" ", "")
    for n in NUM_RE.findall(h):
        n_norm = n.replace(" ", "")
        if len(n_norm) >= 2 and n_norm not in text_norm and (not pub or n_norm != str(pub[0])):
            issues.append(Issue("headline", "high", f"Цифри «{n.strip()}» із заголовка нема в тексті."))
            break

    if not a.og_image:
        issues.append(Issue("image", "high", "Нема og:image — Discover не покаже картку."))
    else:
        if a.og_image_width and a.og_image_width < IMG_MIN_WIDTH:
            issues.append(Issue("image", "high", f"og:image {a.og_image_width}px — треба ≥{IMG_MIN_WIDTH}px."))
        m = IMG_FOLDER_RE.search(a.og_image)
        if m and pub and (int(m.group(1)), int(m.group(2))) < pub:
            issues.append(Issue("image", "medium",
                f"Фото з папки {m.group(1)}_{m.group(2)} — схоже на старе, замінити."))
    if not a.image_alt:
        issues.append(Issue("image", "low", "Нема alt у головного фото — додати опис."))

    if "max-image-preview:large" not in a.robots.lower():
        issues.append(Issue("tech", "high", "Нема max-image-preview:large у robots."))

    authors = Counter(a.authors)
    if any(c > 1 for c in authors.values()):
        issues.append(Issue("tech", "low", "Автор у байлайні дублюється — прибрати дубль."))

    hrefs = Counter(h for _, h in a.links if h and not h.startswith("#"))
    dup = [h for h, c in hrefs.items() if c > 1 and "glavred" in h]
    if dup:
        issues.append(Issue("tech", "low", "Одне внутрішнє посилання стоїть кілька разів — лишити одне."))

    if re.search(r"дивіться відео|смотрите видео", a.text.lower()) and not a.has_video_embed:
        issues.append(Issue("tech", "medium", "«Дивіться відео» є, а відео нема — вставити embed."))

    return issues
