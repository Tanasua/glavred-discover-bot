from bot.models import Article
from bot.parser import parse_article
from bot.rules import check

HTML = """<html><head><title>Галкін у Кишеневі</title>
<meta name="robots" content="index, follow">
<meta property="og:image" content="https://x/img/2026_05/a.jpg">
<meta property="og:image:width" content="1200">
<meta property="article:published_time" content="2026-12-01T18:40:00+02:00">
</head><body><article><h1>"Максим, тобі не пробачать": Галкін спричинив скандал</h1>
<img src="a.jpg"><p>Текст. Дивіться відео нижче.</p></article></body></html>"""


def fixes(html):
    return [i.fix for i in check(parse_article("https://glavred.net/stars/x", html))]


def test_galkin_case():
    f = " | ".join(fixes(HTML))
    assert "скандал" in f
    assert "2026_05" in f
    assert "alt" in f
    assert "max-image-preview" in f
    assert "Дивіться відео" in f


def test_number_missing_from_text():
    a = Article(url="u", h1="Як втягнути нитку за 15 секунд", text="Без цифр.",
                og_image="https://x/2026_12/a.jpg", image_alt="a",
                robots="max-image-preview:large", published="2026-12-01T10:00:00")
    assert any("15" in i.fix for i in check(a))


def test_clean_article():
    a = Article(url="u", h1="Держстат: середня зарплата 33 502 грн", title="t",
                text="Середня зарплата 33 502 грн.", og_image="https://x/2026_12/a.jpg",
                og_image_width=1200, image_alt="фото", robots="max-image-preview:large",
                published="2026-12-01T10:00:00")
    assert check(a) == []
