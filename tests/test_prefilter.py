import time

from bot import prefilter as pf

NOW = time.time()


def _m(text, name="Olena", ago=0, **kw):
    return {"date": NOW - ago, "chat_id": -1, "chat": "Шоубіз", "name": name, "text": text, **kw}


def test_name_in_russian_matches_ukrainian_title():
    c = pf.candidates("Повалій потрапила в скандал через заяву", "", [_m("Повалий выдала бред")], set())
    assert c and "повал" in c[0]["messages"][0]["match_words"]


def test_two_rare_stems_match():
    c = pf.candidates("Забув де припаркувався: у Рівному водій заявив про викрадення", "",
                      [_m("водій з Рівного, який забув де машина")], set())
    assert c


def test_paraphrase_matches_via_article_text():
    lead = "Мешканець Рівного звернувся до поліції, бо не знайшов свою машину на парковці."
    assert pf.candidates("Забув, де лишив авто: курйозний випадок", lead, [_m("мужик у Рівному машину загубив лол")], set())


def test_unrelated_and_common_words_do_not_match():
    common = {"украї", "ракет", "удар"}
    assert pf.candidates("Ракетний удар по Україні", "", [_m("ок"), _m("ракетний удар, україна")], common) == []


def test_manager_task_by_link_title_comes_with_the_reply():
    chat = [
        _m("https://unian.net/x-123.html", name="Anna V", username="anna_voit", ago=3000, message_id=10,
           link_titles=["Повалій привітала окупантів"]),
        _m("беру", name="Olena", username="OlenaBlts", ago=2900, message_id=11, reply_to_id=10),
        _m("кава закінчилась", name="Даша", ago=2800, message_id=12),
        _m("зовсім інше, вчорашнє", name="Даша", ago=20000, message_id=5),
    ]
    c = pf.candidates("Повалій знову оскандалилася", "", chat, set(), managers=["anna_voit"])
    msgs = c[0]["messages"]
    assert [m["text"] for m in msgs] == ["https://unian.net/x-123.html", "беру", "кава закінчилась"]
    assert msgs[0]["manager"] and not msgs[1]["manager"]
    assert msgs[1]["reply_to_id"] == 10 and "match_words" not in msgs[1]
