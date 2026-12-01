from bot.formatter import build, combine_score
from bot.models import Issue

NATO = [
    Issue("image", "medium", "Фото з лютого - замінити."),
    Issue("source", "high", "Джерело анонімне, першоджерело РБК - винести в лід."),
    Issue("tech", "low", "Переговори 10-11.11 у майбутньому часі - оновити."),
    Issue("headline", "high", "«Несподіваний» - у тексті нічого несподіваного, прибрати слово."),
    Issue("source", "medium", "Блок Огризка про вибори в США не по темі - скоротити."),
]
H1 = "У НАТО дали несподіваний прогноз щодо термінів завершення війни"


def test_nato_order_and_length():
    msg = build(5, H1, NATO)
    assert len(msg) <= 500
    lines = msg.split("\n")
    assert lines[0].startswith("⚠️ 5/10")
    assert "Несподіваний" in lines[1]          # заголовок першим
    assert "анонімне" in lines[2]              # потім джерело
    assert lines[-1].startswith("5.") and "Переговори" in lines[-1]  # tech останнім


def test_never_over_500_and_no_cut_items():
    many = [Issue("tech", "low", "х" * 85 + f" {i}.") for i in range(20)]
    msg = build(3, "Заголовок " * 20, many)
    assert len(msg) <= 500
    for line in msg.split("\n")[1:]:
        assert line.endswith(".")              # жоден пункт не обрізаний


def test_long_item_dropped():
    msg = build(4, "T", [Issue("headline", "high", "д" * 120), Issue("tech", "low", "Ок.")])
    assert "д" * 50 not in msg and "1. Ок." in msg


def test_silent_when_good():
    assert build(9, "Заголовок", []).startswith("✅ 9/10, все ок")


def test_combine_score():
    assert combine_score(None, []) == 10
    assert combine_score(8, [Issue("image", "high", "x")]) == 8
    assert combine_score(None, [Issue("image", "high", "x"), Issue("tech", "medium", "y")]) == 7
