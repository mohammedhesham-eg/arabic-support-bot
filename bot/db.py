"""تخزين SQLite: حالة المحادثة، السجل، التذاكر، والتحويلات."""
import json
import sqlite3
import time


class DB:
    def __init__(self, path=":memory:"):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS sessions(chat_id INTEGER PRIMARY KEY, state TEXT NOT NULL, data TEXT NOT NULL, updated REAL);
        CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, role TEXT, text TEXT, ts REAL);
        CREATE INDEX IF NOT EXISTS ix_msg_chat ON messages(chat_id, id);
        CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, name TEXT, phone TEXT, issue TEXT, status TEXT DEFAULT 'open', ts REAL);
        CREATE TABLE IF NOT EXISTS handoffs(chat_id INTEGER PRIMARY KEY, status TEXT, reason TEXT, ts REAL);
        """)

    def get_session(self, chat_id):
        r = self.conn.execute("SELECT state,data FROM sessions WHERE chat_id=?", (chat_id,)).fetchone()
        return (r["state"], json.loads(r["data"])) if r else ("IDLE", {})

    def save_session(self, chat_id, state, data):
        self.conn.execute(
            "INSERT INTO sessions VALUES(?,?,?,?) ON CONFLICT(chat_id) DO UPDATE SET state=excluded.state,data=excluded.data,updated=excluded.updated",
            (chat_id, state, json.dumps(data, ensure_ascii=False), time.time()))
        self.conn.commit()

    def log(self, chat_id, role, text):
        self.conn.execute("INSERT INTO messages(chat_id,role,text,ts) VALUES(?,?,?,?)", (chat_id, role, text, time.time()))
        self.conn.commit()

    def history(self, chat_id, limit=20):
        rows = self.conn.execute("SELECT role,text,ts FROM messages WHERE chat_id=? ORDER BY id DESC LIMIT ?", (chat_id, limit)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def add_ticket(self, chat_id, name, phone, issue):
        cur = self.conn.execute("INSERT INTO tickets(chat_id,name,phone,issue,ts) VALUES(?,?,?,?,?)", (chat_id, name, phone, issue, time.time()))
        self.conn.commit()
        return cur.lastrowid

    def tickets(self, status=None):
        q, a = "SELECT * FROM tickets", ()
        if status:
            q, a = q + " WHERE status=?", (status,)
        return [dict(r) for r in self.conn.execute(q + " ORDER BY id", a)]

    def set_handoff(self, chat_id, status, reason=""):
        self.conn.execute(
            "INSERT INTO handoffs VALUES(?,?,?,?) ON CONFLICT(chat_id) DO UPDATE SET status=excluded.status,reason=excluded.reason,ts=excluded.ts",
            (chat_id, status, reason, time.time()))
        self.conn.commit()

    def handoffs(self, status="open"):
        return [dict(r) for r in self.conn.execute("SELECT * FROM handoffs WHERE status=? ORDER BY ts", (status,))]
