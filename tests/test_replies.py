from bot import collect, replies


class FakeTG:
    def __init__(self, ups): self.ups, self.sent = ups, []
    def updates(self, offset): return self.ups
    def send(self, chat, text, markup=None, parse_mode=None): self.sent.append((chat, text))


def _state():
    return {"tg_offset": 0, "articles": {}, "pending_reason": {}, "reactions": []}


def test_variants():
    assert len(replies.UK) >= 10 and len(replies.RU) == len(replies.UK)
    assert replies.busy_reply() in replies.UK and replies.busy_reply(ru=True) in replies.RU


def test_private_message_gets_reply_group_does_not(tmp_path, monkeypatch):
    monkeypatch.setattr(collect.settings, "WORK", tmp_path)
    monkeypatch.setattr(collect.settings, "CHAT_LOG_PATH", tmp_path / "chat.jsonl")
    ups = [
        {"update_id": 1, "message": {"chat": {"id": 5, "type": "private"}, "from": {"id": 5}, "text": "привіт"}},
        {"update_id": 2, "message": {"chat": {"id": 6, "type": "private"}, "from": {"id": 473668942}, "sticker": {}}},
        {"update_id": 3, "message": {"chat": {"id": -1, "type": "supergroup", "title": "Шоубіз"},
                                     "from": {"id": 7}, "text": "беру тему", "date": 1}},
        {"update_id": 4, "edited_message": {"chat": {"id": 5, "type": "private"}, "from": {"id": 5}, "text": "x"}},
    ]
    tg, st = FakeTG(ups), _state()
    collect.handle_updates(tg, st, lambda s: None, {"ru_editors": ["473668942"]})
    assert [c for c, _ in tg.sent] == [5, 6]
    assert tg.sent[0][1] in replies.UK and tg.sent[1][1] in replies.RU
    assert st["tg_offset"] == 5
    assert "беру тему" in (tmp_path / "chat.jsonl").read_text(encoding="utf-8")
