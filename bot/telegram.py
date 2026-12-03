"""Мінімальний клієнт Telegram Bot API через httpx."""
import json
import os
import re

import httpx

API = "https://api.telegram.org/bot{token}/{method}"


class TG:
    def __init__(self, token: str):
        self.token = token
        self.http = httpx.Client(timeout=40)

    def _call(self, method: str, **params):
        params = {k: v for k, v in params.items() if v is not None}  # null у reply_markup Telegram відхиляє
        r = self.http.post(API.format(token=self.token, method=method), json=params)
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method}: {data.get('description')}")
        return data["result"]

    @staticmethod
    def keyboard(site_url: str, admin_url: str | None):
        row = [{"text": "На сайт", "url": site_url}]
        if admin_url:
            row.append({"text": "В адмінку", "url": admin_url})
        return {"inline_keyboard": [row]}

    @staticmethod
    def _plain(text):
        return re.sub(r"<[^>]+>", "", text).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")

    def send(self, chat_id, text, markup=None, parse_mode=None):
        try:
            return self._call("sendMessage", chat_id=chat_id, text=text, parse_mode=parse_mode,
                              disable_web_page_preview=True, reply_markup=markup)
        except RuntimeError as e:
            if parse_mode and "parse entities" in str(e):  # зламана розмітка — шлемо без неї
                return self.send(chat_id, self._plain(text), markup)
            raise

    def send_photo(self, chat_id, path, caption=None, markup=None, parse_mode=None):
        """sendPhoto з локального файлу (multipart). Підпис ≤1024 знаки — це контролює виклик."""
        data = {"chat_id": str(chat_id)}
        if caption:
            data["caption"] = caption
            if parse_mode:
                data["parse_mode"] = parse_mode
        if markup:
            data["reply_markup"] = json.dumps(markup, ensure_ascii=False)
        with open(path, "rb") as f:
            r = self.http.post(API.format(token=self.token, method="sendPhoto"), data=data,
                               files={"photo": (os.path.basename(path), f, "image/png")})
        res = r.json()
        if not res.get("ok"):
            if caption and parse_mode and "parse entities" in str(res.get("description")):
                return self.send_photo(chat_id, path, self._plain(caption), markup)
            raise RuntimeError(f"Telegram sendPhoto: {res.get('description')}")
        return res["result"]

    def edit(self, chat_id, message_id, text, markup=None, parse_mode=None):
        try:
            return self._call("editMessageText", chat_id=chat_id, message_id=message_id, text=text,
                              parse_mode=parse_mode, disable_web_page_preview=True, reply_markup=markup)
        except RuntimeError as e:
            if "message is not modified" in str(e):
                return None
            if parse_mode and "parse entities" in str(e):
                return self.edit(chat_id, message_id, self._plain(text), markup)
            raise

    def answer_callback(self, cb_id, text=""):
        try:
            return self._call("answerCallbackQuery", callback_query_id=cb_id, text=text)
        except RuntimeError:
            return None  # callback старший за ~15 хв — Telegram його вже не приймає

    def updates(self, offset: int):
        return self._call("getUpdates", offset=offset, timeout=0,
                          allowed_updates=["callback_query", "message", "edited_message"])
