"""طبقة تليجرام: long polling عبر HTTP العادي (urllib) بدون مكتبات."""
import json
import os
import logging
import time
import urllib.parse
import urllib.request

from .engine import Engine, Incoming, Out

log = logging.getLogger(__name__)


class Telegram:
    def __init__(self, token: str, engine: Engine):
        self.base = os.environ.get("TELEGRAM_API_BASE", "https://api.telegram.org") + f"/bot{token}"
        self.engine = engine

    def _call(self, method, params, timeout=40):
        req = urllib.request.Request(f"{self.base}/{method}", data=json.dumps(params).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)

    def send(self, out: Out):
        p = {"chat_id": out.chat_id, "text": out.text[:4000]}
        if out.keyboard:
            p["reply_markup"] = {"keyboard": [[{"text": b} for b in row] for row in out.keyboard], "resize_keyboard": True}
        try:
            self._call("sendMessage", p)
        except Exception as e:
            log.error("send failed to %s: %s", out.chat_id, e)

    def to_incoming(self, upd) -> "Incoming | None":
        msg = upd.get("message")
        if not msg:
            return None
        text = msg.get("text")
        if not text:
            return None
        rt = (msg.get("reply_to_message") or {}).get("text")
        return Incoming(msg["chat"]["id"], text, msg.get("from", {}).get("first_name", ""), rt)

    def run(self):
        offset = None
        log.info("Telegram polling started")
        while True:
            try:
                res = self._call("getUpdates", {"timeout": 30, "offset": offset}, timeout=45)
                for upd in res.get("result", []):
                    offset = upd["update_id"] + 1
                    inc = self.to_incoming(upd)
                    if inc is None:
                        continue
                    try:
                        for o in self.engine.handle(inc):
                            self.send(o)
                    except Exception:
                        log.exception("handler error")
                        self.send(Out(inc.chat_id, "حصل خطأ مؤقت، جرب تاني بعد لحظات 🙏"))
            except Exception as e:
                log.warning("poll error: %s", e)
                time.sleep(3)
