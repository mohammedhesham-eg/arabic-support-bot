import logging
import os
import sys

from .config import Config
from .db import DB
from .engine import Engine, Incoming
from .rag import Retriever
from .telegram import Telegram


def build(cfg: Config) -> Engine:
    d = os.path.dirname(cfg.db_path)
    if d:
        os.makedirs(d, exist_ok=True)
    return Engine(cfg, DB(cfg.db_path), Retriever.from_dir(cfg.kb_dir))


def cli(engine: Engine):
    """وضع الكونسول: تجربة المحادثة بدون تليجرام. اكتب 'staff: ...' للتحدث كموظف."""
    print("وضع الكونسول (Ctrl+C للخروج). اكتب 'staff: /open' لمحاكاة الموظف.")
    cust, staff = 1001, engine.cfg.staff_chat_id or -1
    while True:
        try:
            line = input("أنت> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        is_staff = line.startswith("staff:")
        msg = Incoming(staff if is_staff else cust, line[6:].strip() if is_staff else line, "عميل")
        for o in engine.handle(msg):
            tag = "موظف" if o.chat_id == staff else "بوت"
            print(f"[{tag}] {o.text}")


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config.from_env()
    engine = build(cfg)
    mode = sys.argv[1] if len(sys.argv) > 1 else ("telegram" if cfg.telegram_token else "cli")
    logging.info("LLM: %s | RAG chunks: %d", "on" if engine.llm.enabled else "off (fallback)", len(engine.rag.chunks))
    if mode == "cli":
        cli(engine)
    else:
        if not cfg.telegram_token:
            sys.exit("TELEGRAM_BOT_TOKEN غير مضبوط. استخدم: python -m bot cli")
        Telegram(cfg.telegram_token, engine).run()


if __name__ == "__main__":
    main()
