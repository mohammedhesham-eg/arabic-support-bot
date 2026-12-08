"""اختبار طبقة تليجرام ضد خادم HTTP وهمي يحاكي Bot API (بدون إنترنت)."""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from bot.config import Config
from bot.db import DB
from bot.engine import Engine
from bot.rag import Retriever
from bot.telegram import Telegram

KB = os.path.join(os.path.dirname(__file__), "..", "data", "kb")


class Fake(BaseHTTPRequestHandler):
    sent = []
    updates = [{"update_id": 1, "message": {"chat_id": 1, "chat": {"id": 42}, "from": {"first_name": "منى"}, "text": "الشحن بكام؟"}},
               {"update_id": 2, "message": {"chat": {"id": 42}, "from": {"first_name": "منى"}, "photo": []}}]

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path.endswith("/getUpdates"):
            res = {"ok": True, "result": Fake.updates}
        else:
            Fake.sent.append(body)
            res = {"ok": True, "result": {}}
        data = json.dumps(res).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

    def log_message(self, *a): pass


class TelegramTest(unittest.TestCase):
    def test_roundtrip(self):
        srv = HTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        os.environ["TELEGRAM_API_BASE"] = f"http://127.0.0.1:{srv.server_port}"
        eng = Engine(Config(kb_dir=KB), DB(":memory:"), Retriever.from_dir(KB))
        tg = Telegram("TOKEN", eng)
        res = tg._call("getUpdates", {})
        for upd in res["result"]:
            inc = tg.to_incoming(upd)
            if inc:
                for o in eng.handle(inc):
                    tg.send(o)
        srv.shutdown()
        self.assertEqual(len(Fake.sent), 1)  # الرسالة غير النصية اتجاهلت
        self.assertEqual(Fake.sent[0]["chat_id"], 42)
        self.assertIn("جنيه", Fake.sent[0]["text"])
        self.assertIn("keyboard", Fake.sent[0]["reply_markup"])


if __name__ == "__main__":
    unittest.main()
