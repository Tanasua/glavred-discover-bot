from dataclasses import dataclass, field

# Пріоритет: заголовок/обіцянка → джерело → фото → технічні дрібниці
CATEGORY_ORDER = {"headline": 0, "source": 1, "image": 2, "tech": 3}
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass
class Issue:
    category: str   # headline | source | image | tech
    severity: str   # high | medium | low
    fix: str        # одне речення, ≤90 знаків

    def sort_key(self):
        return (CATEGORY_ORDER.get(self.category, 9), SEVERITY_ORDER.get(self.severity, 9))


@dataclass
class Article:
    url: str
    h1: str = ""
    title: str = ""
    og_image: str = ""
    og_image_width: int = 0
    image_alt: str = ""
    image_has_author: bool = False
    authors: list = field(default_factory=list)
    published: str = ""        # ISO
    text: str = ""
    links: list = field(default_factory=list)   # [(anchor, href)]
    has_video_embed: bool = False
    robots: str = ""
    ru_url: str = ""          # російська версія (hreflang="ru"), домен glavred.info
