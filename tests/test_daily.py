from datetime import datetime, timezone

from bot import daily


def test_kyiv_day_boundary():
    # 22:30 UTC 14 грудня — це вже 15 грудня в Києві (UTC+2)
    assert daily.today(datetime(2026, 12, 14, 22, 30, tzinfo=timezone.utc)) == "2026-12-15"


def test_mark_and_already_reset_next_day():
    st = {}
    daily.mark(st, 42, "2026-12-15")
    assert not daily.already(st, 42, "2026-12-15")          # 1 з 2 — ще можна
    daily.mark(st, 42, "2026-12-15")
    assert daily.already(st, 42, "2026-12-15") and not daily.already(st, 7, "2026-12-15")
    assert daily.already(st, 42, "2026-12-15", limit=1) and not daily.already(st, 42, "2026-12-15", limit=3)
    assert not daily.already(st, 42, "2026-12-16")
    assert list(st["daily"]) == ["2026-12-16"]   # старі дні прибираються


def test_possible_authors_skips_managers_without_match():
    threads = [{"messages": [
        {"user_id": 1, "username": "anna_voit", "manager": True},                       # задача менеджера
        {"user_id": 2, "username": "OlenaBlts", "manager": False},                       # відгукнулась
        {"user_id": 3, "username": "t_sydo", "manager": True, "match_words": ["повал"]},  # менеджер сам про тему
    ]}]
    assert daily.possible_authors(threads) == {"2", "3"}


def test_old_list_format_counts_as_one():
    st = {"daily": {"2026-12-15": ["42"]}}
    assert daily.count(st, 42, "2026-12-15") == 1


def test_publish_sends_only_first_two_per_editor_per_day(tmp_path, monkeypatch):
    import json
    from bot import publish, settings
    work = tmp_path / "work"; work.mkdir()
    monkeypatch.setattr(settings, "PENDING_PATH", work / "pending.json")
    monkeypatch.setattr(settings, "REVIEWS_PATH", work / "reviews.json")
    monkeypatch.setattr(settings, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.setattr(settings, "config", lambda: {"draft": False, "report_chat_id": -99, "silent_score": 8})
    monkeypatch.setattr(settings, "token", lambda: "t")
    sent = []

    class FakeTG:
        def __init__(self, token): pass
        keyboard = staticmethod(lambda s, a: None)
        def send(self, chat, text, markup=None, parse_mode=None):
            sent.append(chat); return {"message_id": 1}
    monkeypatch.setattr(publish, "TG", FakeTG)
    m = {"editor": "Olena", "user_id": 478334811, "chat": "Шоубіз"}
    urls = ["https://x/a", "https://x/b", "https://x/c"]
    (work / "pending.json").write_text(json.dumps([{"url": u, "key": u[-1], "h1": "H", "rule_issues": []} for u in urls]))
    (work / "reviews.json").write_text(json.dumps({u: {"match": m, "score": 7, "issues": [], "message": "Привіт"} for u in urls}))
    publish.main()
    assert sent == [478334811, -99] * 2   # лише дві перші статті: редактору + копія в звітний чат
    st = json.loads((tmp_path / "state.json").read_text())
    assert "https://x/c" in st["seen"]
