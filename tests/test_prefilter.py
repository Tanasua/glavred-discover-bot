import time

from bot import prefilter as pf


def _chat(*texts, name="Olena"):
    return [{"date": time.time(), "name": name, "text": t} for t in texts]


def test_name_in_russian_matches_ukrainian_title():
    c = pf.candidates("Повалій потрапила в скандал через заяву", "", _chat("Повалий выдала бред, беру"), set())
    assert c and "повал" in c[0]["shared"]


def test_two_rare_stems_match():
    c = pf.candidates("Забув де припаркувався: у Рівному водій заявив про викрадення", "",
                      _chat("беру водія з Рівного, який забув де машина"), set())
    assert c


def test_unrelated_and_common_words_do_not_match():
    common = {"украї", "ракет", "удар"}
    assert pf.candidates("Ракетний удар по Україні", "", _chat("ок", "ракетний удар, україна"), common) == []



def test_paraphrase_matches_via_article_text():
    lead = "Мешканець Рівного звернувся до поліції, бо не знайшов свою машину на парковці. Згодом з'ясувалося..."
    c = pf.candidates("Забув, де лишив авто: курйозний випадок", lead, _chat("мужик у Рівному машину загубив лол"), set())
    assert c
