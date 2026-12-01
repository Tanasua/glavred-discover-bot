"""Мінімальний клієнт Telegram Bot API через httpx."""
import httpx

API = "https://api.telegram.org/bot{token}/{method}"


class TG:
    def __init__(self, token: str):
        self.token = token
        self.http = httpx.Client(timeout=40)

    def _call(self, method: str, **params):
        r = self.http.post(API.format(token=self.token, method=method), json=params)
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method}: {data.get('description')}")
        return data["result"]

    @staticmethod
    def keyboard(aid: int, url: str):
        return {"inline_keyboard": [
            [{"text": "✅ Виправив", "callback_data": f"fixed:{aid}"},
             {"text": "🙅 Не згоден", "callback_data": f"disagree:{aid}"}],
            [{"text": "📄 Детальніше", "callback_data": f"more:{aid}"},
             {"text": "⏭ Пропустити", "callback_data": f"skip:{aid}"},
             {"text": "🔗 Стаття", "url": url}],
        ]}

    def send(self, chat_id, text, markup=None):
        return self._call("sendMessage", chat_id=chat_id, text=text,
                          disable_web_page_preview=True, reply_markup=markup)

    def edit(self, chat_id, message_id, text, markup=None):
        try:
            return self._call("editMessageText", chat_id=chat_id, message_id=message_id,
                              text=text, disable_web_page_preview=True, reply_markup=markup)
        except RuntimeError as e:
            if "message is not modified" in str(e):
                return None
            raise

    def answer_callback(self, cb_id, text=""):
        return self._call("answerCallbackQuery", callback_query_id=cb_id, text=text)

    def updates(self, offset: int):
        return self._call("getUpdates", offset=offset, timeout=25,
                          allowed_updates=["callback_query", "message"])
