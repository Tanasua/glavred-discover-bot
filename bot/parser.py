"""Парсинг сторінки статті. Селектори загальні (og/meta/h1/article);
під реальну верстку glavred.net їх треба звірити — я HTML сайту в цьому
контейнері не перевіряв."""
import json

from bs4 import BeautifulSoup

from .models import Article


def _meta(soup, **attrs):
    tag = soup.find("meta", attrs=attrs)
    return (tag.get("content") or "").strip() if tag else ""


def parse_article(url: str, html: str) -> Article:
    soup = BeautifulSoup(html, "html.parser")
    a = Article(url=url)
    h1 = soup.find("h1")
    a.h1 = h1.get_text(" ", strip=True) if h1 else ""
    a.title = soup.title.get_text(strip=True) if soup.title else ""
    a.og_image = _meta(soup, property="og:image")
    try:
        a.og_image_width = int(_meta(soup, property="og:image:width") or 0)
    except ValueError:
        a.og_image_width = 0
    a.robots = _meta(soup, name="robots")
    ru = soup.find("link", attrs={"rel": "alternate", "hreflang": "ru"})
    a.ru_url = (ru.get("href") or "").strip() if ru else ""
    a.published = _meta(soup, property="article:published_time")

    # автори з JSON-LD
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(s.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        for item in data if isinstance(data, list) else [data]:
            if not isinstance(item, dict):
                continue
            au = item.get("author")
            for x in au if isinstance(au, list) else [au]:
                if isinstance(x, dict) and x.get("name"):
                    a.authors.append(x["name"])
            if not a.published and item.get("datePublished"):
                a.published = item["datePublished"]

    body = soup.find("article") or soup.body or soup
    img = body.find("img")
    if img:
        a.image_alt = (img.get("alt") or "").strip()
        fig = img.find_parent("figure")
        a.image_has_author = bool(fig and fig.find("figcaption"))
    a.text = "\n".join(p.get_text(" ", strip=True) for p in body.find_all("p"))
    a.links = [(x.get_text(" ", strip=True), x.get("href", "")) for x in body.find_all("a", href=True)]
    a.has_video_embed = bool(
        body.find("iframe", src=lambda s: s and ("youtube" in s or "youtu.be" in s or "video" in s))
        or body.find("video")
    )
    return a
