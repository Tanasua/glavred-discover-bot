import pytest

from bot.collect import ET, NS, key
from bot.publish import validate


def test_validate_ok():
    s, iss = validate({"score": 6, "issues": [{"category": "source", "severity": "high", "fix": "x"}]})
    assert s == 6 and iss[0].category == "source"


@pytest.mark.parametrize("bad", [
    {"score": 11, "issues": []},
    {"score": 5, "issues": [{"category": "foo", "severity": "high", "fix": "x"}]},
])
def test_validate_rejects(bad):
    with pytest.raises(ValueError):
        validate(bad)


def test_key_fits_callback_data():
    assert len("disagree:" + key("https://glavred.net/" + "x" * 300)) <= 64


def test_human_message_used_and_capped():
    from bot.publish import human_message, MAX_HUMAN
    assert human_message(None) is None
    assert human_message({"message": "  "}) is None
    assert human_message({"message": " Привіт! "}) == "Привіт!"
    long = human_message({"message": "а" * (MAX_HUMAN + 50)})
    assert len(long) == MAX_HUMAN and long.endswith("…")


def test_main_end_to_end_with_fake_telegram(tmp_path, monkeypatch):
    """pending без поля authors (як пише collect) + match/skip у reviews → одне повідомлення, черга прибрана."""
    import json
    from bot import publish, settings
    work = tmp_path / "work"; work.mkdir()
    monkeypatch.setattr(settings, "PENDING_PATH", work / "pending.json")
    monkeypatch.setattr(settings, "REVIEWS_PATH", work / "reviews.json")
    monkeypatch.setattr(settings, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(settings, "config", lambda: {"chat_id": "42", "silent_score": 8})
    monkeypatch.setattr(settings, "token", lambda: "t")
    sent = []

    class FakeTG:
        def __init__(self, token): pass
        keyboard = staticmethod(lambda s, a: None)
        def send(self, chat, text, markup=None, parse_mode=None):
            sent.append((chat, text)); return {"message_id": 1}
    monkeypatch.setattr(publish, "TG", FakeTG)
    monkeypatch.setattr(publish, "fetch_h1", lambda u: "не має викликатися для укр")
    pend = [{"url": u, "key": u[-3:], "h1": "H", "rule_issues": []} for u in ("https://x/a", "https://x/b")]
    (work / "pending.json").write_text(json.dumps(pend))
    (work / "reviews.json").write_text(json.dumps({
        "https://x/a": {"match": {"editor": "alexei T"}, "score": 6, "issues": [], "message": "Привіт!"},
        "https://x/b": {"match": None}}))
    publish.main()
    assert sent == [("42", "H\n<b>Оцінка відповідності Discover: 6/10</b>\n\nПривіт!")]
    assert not (work / "pending.json").exists()
    st = json.loads((tmp_path / "state.json").read_text())
    assert "https://x/b" in st["seen"] and st["articles"]["https://x/a"]["match"]["editor"] == "alexei T"


def test_buttons_site_and_admin():
    from bot.publish import buttons
    u = "https://glavred.net/lifehack/santehnik-10817258.html"
    cfg = {"ru_editors": ["anna_writes", "473668942"]}
    kb = buttons(u, "", {"editor": "Olena", "username": "OlenaBlts", "user_id": 1}, cfg)["inline_keyboard"][0]
    assert [b["text"] for b in kb] == ["На сайт", "В адмінку"]
    assert kb[0]["url"] == u
    assert kb[1]["url"] == "https://cms.glavred.info/admin/mapping/post/10817258/edit"
    ru = buttons(u, "", {"editor": "alexei T", "username": None, "user_id": 473668942}, cfg)["inline_keyboard"][0]
    assert ru[0]["url"] == "https://glavred.info/lifehack/santehnik-10817258.html"
    ru2 = buttons(u, "https://glavred.info/x-10817258.html", {"username": "@Anna_Writes"}, cfg)["inline_keyboard"][0]
    assert ru2[0]["url"] == "https://glavred.info/x-10817258.html"


def test_to_html_paragraphs_bold_italic_headlines():
    from bot.publish import to_html
    out = to_html("Привіт, Олено!\n\nЗаголовок **обіцяє скандал**, а в тексті __«нічого такого»__ <тег>.", ["Варіант 1", "A & B"])
    assert out == ("Привіт, Олено!\n\nЗаголовок <b>обіцяє скандал</b>, а в тексті <i>«нічого такого»</i> &lt;тег&gt;."
                   "\n\n<b>Варіанти заголовка:</b>\n• Варіант 1\n• A &amp; B")
    assert "Варианты заголовка" in to_html("x", ["y"], ru=True)
    assert to_html("одна ** зірочка", []) == "одна ** зірочка"


def test_score_line_on_top():
    from bot.publish import to_html
    assert to_html("Привіт", [], score=6).startswith("<b>Оцінка відповідності Discover: 6/10</b>\n\nПривіт")
    assert to_html("Привет", [], ru=True, score=9).startswith("<b>Оценка соответствия Discover: 9/10</b>")


def test_title_above_score_ru_from_info():
    from bot.publish import current_title, to_html
    p = {"url": "https://glavred.net/x/a-1.html", "h1": "Укр заголовок", "ru_url": ""}
    seen = []
    fetch = lambda u: seen.append(u) or "Рус заголовок"
    assert current_title(p, ru=False, fetch=fetch) == "Укр заголовок" and not seen
    assert current_title(p, ru=True, fetch=fetch) == "Рус заголовок"
    assert seen == ["https://glavred.info/x/a-1.html"]
    assert current_title(p, ru=True, fetch=lambda u: "") == "Укр заголовок"  # фолбек
    out = to_html("Привіт", [], score=7, title="A & B")
    assert out.startswith("A &amp; B\n<b>Оцінка відповідності Discover: 7/10</b>\n\nПривіт")


def _run_prod(tmp_path, monkeypatch, fail_for=()):
    import json
    from bot import publish, settings
    work = tmp_path / "work"; work.mkdir()
    monkeypatch.setattr(settings, "PENDING_PATH", work / "pending.json")
    monkeypatch.setattr(settings, "REVIEWS_PATH", work / "reviews.json")
    monkeypatch.setattr(settings, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(settings, "config", lambda: {"draft": False, "chat_id": "42", "report_chat_id": -99,
                                                     "silent_score": 8, "ru_editors": []})
    monkeypatch.setattr(settings, "token", lambda: "t")
    sent = []

    class FakeTG:
        def __init__(self, token): pass
        keyboard = staticmethod(lambda s, a: None)
        def send(self, chat, text, markup=None, parse_mode=None):
            if chat in fail_for:
                raise RuntimeError("Telegram sendMessage: Forbidden: bot can't initiate conversation with a user")
            sent.append((chat, text)); return {"message_id": 1}
    monkeypatch.setattr(publish, "TG", FakeTG)
    (work / "pending.json").write_text(json.dumps([{"url": "https://x/a", "key": "a", "h1": "H", "rule_issues": []}]))
    (work / "reviews.json").write_text(json.dumps({"https://x/a": {
        "match": {"editor": "Olena", "username": "OlenaBlts", "user_id": 478334811, "chat": "Шоубіз"},
        "score": 7, "issues": [], "message": "Привіт!"}}))
    publish.main()
    return sent


def test_prod_sends_to_editor_and_report(tmp_path, monkeypatch):
    sent = _run_prod(tmp_path, monkeypatch)
    assert [c for c, _ in sent] == [478334811, -99]
    assert sent[1][1].startswith("→ Olena (@OlenaBlts), чат «Шоубіз»\n\n")
    assert sent[1][1].endswith(sent[0][1])


def test_prod_undelivered_still_reported(tmp_path, monkeypatch):
    sent = _run_prod(tmp_path, monkeypatch, fail_for=(478334811,))
    assert [c for c, _ in sent] == [-99]
    assert "⚠️ не доставлено: редактор не натиснув Start у боті" in sent[0][1]


class _PhotoTG:
    def __init__(self, fail_photo=False):
        self.calls, self.fail_photo = [], fail_photo

    def send_photo(self, chat, path, caption=None, markup=None, parse_mode=None):
        if self.fail_photo:
            raise RuntimeError("Telegram sendPhoto: Bad Request")
        self.calls.append(("photo", chat, caption, markup)); return {"message_id": 7}

    def send(self, chat, text, markup=None, parse_mode=None):
        self.calls.append(("text", chat, text, markup)); return {"message_id": 8}


def test_deliver_photo_with_caption(tmp_path):
    from bot.publish import deliver
    png = tmp_path / "s.png"; png.write_bytes(b"x")
    tg = _PhotoTG()
    msg = deliver(tg, 1, "<b>Оцінка</b> коротко", {"k": 1}, "HTML", str(png))
    assert tg.calls == [("photo", 1, "<b>Оцінка</b> коротко", {"k": 1})] and msg["message_id"] == 7


def test_deliver_long_text_goes_after_photo(tmp_path):
    from bot.publish import deliver, CAPTION_MAX
    png = tmp_path / "s.png"; png.write_bytes(b"x")
    tg = _PhotoTG()
    text = "<b>" + "а" * (CAPTION_MAX + 1) + "</b>"   # 1025 видимих символів — не вміщається
    deliver(tg, 1, text, {"k": 1}, "HTML", str(png))
    assert [c[0] for c in tg.calls] == ["photo", "text"]
    assert tg.calls[0][2] is None and tg.calls[0][3] is None   # фото без підпису й кнопок
    assert tg.calls[1][2] == text and tg.calls[1][3] == {"k": 1}


def test_deliver_caption_limit_counts_visible_chars(tmp_path):
    from bot.publish import deliver, CAPTION_MAX
    png = tmp_path / "s.png"; png.write_bytes(b"x")
    tg = _PhotoTG()
    deliver(tg, 1, "<b>" + "а" * CAPTION_MAX + "</b>", None, "HTML", str(png))
    assert [c[0] for c in tg.calls] == ["photo"]   # рівно 1024 видимі (теги не рахуються) — вміщається


def test_deliver_without_or_broken_screenshot_sends_text(tmp_path):
    from bot.publish import deliver
    png = tmp_path / "s.png"; png.write_bytes(b"x")
    for shot, tg in ((None, _PhotoTG()), (str(tmp_path / "nope.png"), _PhotoTG()), (str(png), _PhotoTG(fail_photo=True))):
        deliver(tg, 1, "текст", None, None, shot)
        assert tg.calls == [("text", 1, "текст", None)]
