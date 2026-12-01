import time

from bot import prefilter as pf


def _chat(*texts, name="Olena"):
    return [{"date": time.time(), "name": name, "text": t} for t in texts]


def test_name_in_russian_matches_ukrainian_title():
    c = pf.candidates("Повалій потрапила в скандал через заяву", "", [], _chat("Повалий выдала бред, беру"), set())
    assert c and "повал" in c[0]["shared"]


def test_two_rare_stems_match():
    c = pf.candidates("Забув де припаркувався: у Рівному водій заявив про викрадення", "", [],
                      _chat("беру водія з Рівного, який забув де машина"), set())
    assert c


def test_unrelated_and_common_words_do_not_match():
    common = {"украї", "ракет", "удар"}
    assert pf.candidates("Ракетний удар по Україні", "", [], _chat("ок", "ракетний удар, україна"), common) == []


def test_byline_author_messages_pass_without_shared_words():
    c = pf.candidates("Помер легендарний актор Майкл Кейн", "", ["Олена Кюпелі"],
                      _chat("там британця не стало, роблю", name="Olena"), set())
    assert c and c[0]["by_byline_author"]


def test_same_person():
    assert pf.same_person("Olena", "Олена Кюпелі")
    assert pf.same_person("Марія Николишин", "Марія Николишин")
    assert not pf.same_person("Olena", "Інна Ковенько")
    assert not pf.same_person("Марія Петренко", "Марія Николишин")
