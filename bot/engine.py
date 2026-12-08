"""محرك المحادثة (مستقل عن تليجرام): يستقبل رسالة ويرجع قائمة ردود. كل الحالة محفوظة في SQLite."""
import re
from dataclasses import dataclass, field
from typing import List, Optional

from .arabic import has_any, normalize
from .config import Config
from .db import DB
from .llm import LLM
from .rag import Retriever

MENU = [["📦 الشحن والتوصيل", "↩️ الاسترجاع"], ["💳 الدفع", "🛠 الضمان"], ["📝 تسجيل طلب/شكوى", "👤 التحدث مع موظف"]]
YESNO = [["نعم", "لا"]]
CANCEL = [["/cancel"]]

HUMAN_WORDS = ["موظف", "بشري", "شخص حقيقي", "انسان", "اتكلم مع حد", "كلم حد", "اكلم حد", "مسؤول", "مدير", "human", "agent", "التحدث مع موظف"]
TICKET_WORDS = ["تسجيل طلب", "شكوي", "اشتكي", "ابلاغ", "تذكره", "طلب دعم", "سجل لي", "سجلي"]
GREET = ["السلام عليكم", "سلام عليكم", "مرحبا", "اهلا", "هلا", "صباح الخير", "مساء الخير", "هاي", "hello", "hi"]
THANKS = ["شكرا", "تسلم", "جزاك الله", "thanks", "متشكر"]
BYE = ["مع السلامه", "باي", "bye"]
YES = ["نعم", "ايوه", "ايوا", "اه", "أكيد", "تمام", "اكد", "yes", "ok", "موافق"]
NO = ["لا", "لأ", "no", "الغاء", "مش موافق"]


@dataclass
class Incoming:
    chat_id: int
    text: str
    name: str = ""
    reply_to_text: Optional[str] = None


@dataclass
class Out:
    chat_id: int
    text: str
    keyboard: Optional[list] = None


def normalize_phone(raw: str) -> Optional[str]:
    """يقبل أرقام موبايل مصرية: 01012345678 / +201012345678 / 00201012345678."""
    d = re.sub(r"[\s\-().]", "", normalize(raw))
    d = re.sub(r"^(\+?20|0020)", "0", d)
    return d if re.fullmatch(r"01[0125]\d{8}", d) else None


def _is(text, words):
    n = normalize(text).strip()
    return n in {normalize(w) for w in words}


class Engine:
    def __init__(self, cfg: Config, db: DB, retriever: Retriever, llm: Optional[LLM] = None):
        self.cfg, self.db, self.rag = cfg, db, retriever
        self.llm = llm or LLM(cfg.llm_api_key, cfg.llm_base_url, cfg.llm_model, cfg.company_name)

    # ---------- نقطة الدخول ----------
    def handle(self, msg: Incoming) -> List[Out]:
        if self.cfg.staff_chat_id and msg.chat_id == self.cfg.staff_chat_id:
            return self._staff(msg)
        self.db.log(msg.chat_id, "user", msg.text)
        outs = self._customer(msg)
        for o in outs:
            if o.chat_id == msg.chat_id:
                self.db.log(msg.chat_id, "bot", o.text)
        return outs

    # ---------- العميل ----------
    def _customer(self, m: Incoming) -> List[Out]:
        cid, text = m.chat_id, m.text.strip()
        state, data = self.db.get_session(cid)
        if m.name and not data.get("tg_name"):
            data["tg_name"] = m.name

        if text.startswith("/start"):
            self.db.save_session(cid, "IDLE" if state != "HUMAN" else state, data)
            return [Out(cid, f"أهلاً بك في {self.cfg.company_name} 👋\nأنا مساعد خدمة العملاء الآلي. اسألني عن الشحن أو الاسترجاع أو الدفع أو الضمان، أو اختر من القائمة.", MENU)]
        if text.startswith("/help"):
            return [Out(cid, "الأوامر:\n/start القائمة\n/ticket تسجيل طلب أو شكوى\n/human التحدث مع موظف\n/cancel إلغاء الخطوة الحالية\n/bot الرجوع للمساعد الآلي", MENU)]
        if text.startswith("/cancel"):
            self.db.save_session(cid, "IDLE" if state != "HUMAN" else state, {k: v for k, v in data.items() if k == "tg_name"})
            return [Out(cid, "تم الإلغاء. أقدر أساعدك في إيه؟", MENU)]

        if state == "HUMAN":
            return self._in_human(cid, text, data)
        if state in ("ASK_NAME", "ASK_PHONE", "ASK_ISSUE", "CONFIRM"):
            return self._collect(cid, text, state, data)

        if text.startswith("/human") or has_any(text, HUMAN_WORDS):
            return self._handoff(cid, data, "طلب العميل")
        if text.startswith("/ticket") or has_any(text, TICKET_WORDS):
            return self._start_ticket(cid, data)
        if _is(text, GREET) or any(normalize(text).startswith(normalize(g)) and len(text) < 25 for g in GREET):
            return [Out(cid, f"أهلاً وسهلاً في {self.cfg.company_name} 🌟 تحب أساعدك في إيه؟", MENU)]
        if _is(text, THANKS) or has_any(text, ["شكرا"]) and len(text) < 20:
            return [Out(cid, "العفو! لو احتجت أي حاجة تانية أنا موجود 🙏", MENU)]
        if _is(text, BYE):
            return [Out(cid, "مع السلامة، يوم سعيد! 👋")]
        return self._answer(cid, text, data)

    def _answer(self, cid, text, data) -> List[Out]:
        hits = self.rag.search(text, self.cfg.top_k)
        good = [h for h in hits if h.confidence >= self.cfg.min_score]
        if not good:
            data["misses"] = data.get("misses", 0) + 1
            self.db.save_session(cid, "IDLE", data)
            reply = "معنديش معلومة مؤكدة عن ده في ملفات الشركة."
            if data["misses"] >= 2:
                data["misses"] = 0
                self.db.save_session(cid, "IDLE", data)
                reply += "\nتحب أحوّلك لموظف بشري؟ اكتب «موظف» أو اضغط الزر."
            else:
                reply += "\nممكن تعيد صياغة السؤال، أو اختر من القائمة."
            return [Out(cid, reply, MENU)]
        data["misses"] = 0
        self.db.save_session(cid, "IDLE", data)
        llm_text = self.llm.answer(text, [h.chunk for h in good]) if self.llm.enabled else None
        if llm_text:
            return [Out(cid, llm_text, MENU)]
        top = good[0].chunk
        return [Out(cid, f"{top.text}\n\n— المصدر: {top.title}", MENU)]

    # ---------- جمع البيانات ----------
    def _start_ticket(self, cid, data, reason="") -> List[Out]:
        data = {"tg_name": data.get("tg_name", ""), "reason": reason}
        self.db.save_session(cid, "ASK_NAME", data)
        return [Out(cid, "تمام، هسجل طلبك على خطوات بسيطة (تقدر تكتب /cancel في أي وقت).\nالخطوة ١/٣: اسمك الكامل إيه؟", CANCEL)]

    def _collect(self, cid, text, state, data) -> List[Out]:
        if state == "ASK_NAME":
            if len(text) < 2 or re.search(r"\d", text) or len(text) > 60:
                return [Out(cid, "من فضلك اكتب اسمك بالحروف (بدون أرقام).", CANCEL)]
            data["name"] = text
            self.db.save_session(cid, "ASK_PHONE", data)
            return [Out(cid, f"أهلاً {text}.\nالخطوة ٢/٣: رقم موبايلك للتواصل (مثال: 01012345678)؟", CANCEL)]
        if state == "ASK_PHONE":
            ph = normalize_phone(text)
            if not ph:
                return [Out(cid, "الرقم مش مظبوط. اكتب رقم موبايل مصري من ١١ رقم يبدأ بـ 010 أو 011 أو 012 أو 015.", CANCEL)]
            data["phone"] = ph
            self.db.save_session(cid, "ASK_ISSUE", data)
            return [Out(cid, "الخطوة ٣/٣: اوصف طلبك أو مشكلتك في رسالة واحدة (ويُفضّل رقم الطلب لو موجود).", CANCEL)]
        if state == "ASK_ISSUE":
            if len(text) < 5:
                return [Out(cid, "الوصف قصير جدًا، اكتب تفاصيل أكتر شوية من فضلك.", CANCEL)]
            data["issue"] = text
            self.db.save_session(cid, "CONFIRM", data)
            return [Out(cid, f"راجع بياناتك:\n👤 {data['name']}\n📞 {data['phone']}\n📝 {text}\n\nأسجّل الطلب؟", YESNO)]
        # CONFIRM
        if _is(text, YES):
            tid = self.db.add_ticket(cid, data["name"], data["phone"], data["issue"])
            keep = {"tg_name": data.get("tg_name", "")}
            outs = [Out(cid, f"تم تسجيل طلبك برقم #{tid} ✅ هيتواصل معاك فريقنا على {data['phone']}.", MENU)]
            if self.cfg.staff_chat_id:
                outs.append(Out(self.cfg.staff_chat_id, f"🎫 تذكرة جديدة #{tid}\nالعميل: {data['name']} ({cid})\nالموبايل: {data['phone']}\nالمشكلة: {data['issue']}" + (f"\nالسبب: {data['reason']}" if data.get("reason") else "")))
            self.db.save_session(cid, "IDLE", keep)
            return outs
        if _is(text, NO):
            self.db.save_session(cid, "IDLE", {"tg_name": data.get("tg_name", "")})
            return [Out(cid, "تمام، ما سجلتش حاجة. أقدر أساعدك في إيه؟", MENU)]
        return [Out(cid, "اكتب «نعم» للتسجيل أو «لا» للإلغاء.", YESNO)]

    # ---------- التحويل لموظف ----------
    def _handoff(self, cid, data, reason) -> List[Out]:
        if not self.cfg.staff_chat_id:
            outs = self._start_ticket(cid, data, reason="طلب موظف بشري (لا توجد قناة موظفين متصلة)")
            outs[0].text = "حاليًا مفيش موظف متصل بالبوت، فهسجل بياناتك وفريقنا هيتواصل معاك.\n" + outs[0].text
            return outs
        self.db.set_handoff(cid, "open", reason)
        self.db.save_session(cid, "HUMAN", data)
        hist = self.db.history(cid, 8)
        lines = "\n".join(("العميل: " if h["role"] == "user" else "البوت: ") + h["text"][:200] for h in hist)
        who = data.get("tg_name") or "عميل"
        staff = Out(self.cfg.staff_chat_id,
                    f"🙋 طلب تحويل #{cid}\nالاسم: {who}\nالسبب: {reason}\n\nآخر المحادثة:\n{lines}\n\nللرد: /reply {cid} نص الرد  (أو Reply على هذه الرسالة)\nللإنهاء: /close {cid}")
        return [Out(cid, "تمام، حوّلت محادثتك لموظف. اكتب رسالتك وهيرد عليك قريبًا 👤\n(للرجوع للمساعد الآلي اكتب /bot)", [["/bot"]]), staff]

    def _in_human(self, cid, text, data) -> List[Out]:
        if text.startswith("/bot"):
            self.db.set_handoff(cid, "closed", "العميل رجع للبوت")
            self.db.save_session(cid, "IDLE", data)
            outs = [Out(cid, "رجعت للمساعد الآلي. اسألني أي حاجة.", MENU)]
            if self.cfg.staff_chat_id:
                outs.append(Out(self.cfg.staff_chat_id, f"ℹ️ العميل #{cid} رجع للبوت."))
            return outs
        return [Out(self.cfg.staff_chat_id, f"💬 #{cid} {data.get('tg_name','')}: {text}")]

    # ---------- الموظف ----------
    def _staff(self, m: Incoming) -> List[Out]:
        t, sid = m.text.strip(), m.chat_id
        if t.startswith("/open"):
            hs = self.db.handoffs("open")
            return [Out(sid, "محادثات مفتوحة:\n" + "\n".join(f"#{h['chat_id']} - {h['reason']}" for h in hs) if hs else "مفيش محادثات مفتوحة.")]
        if t.startswith("/tickets"):
            ts = self.db.tickets("open")
            return [Out(sid, "\n".join(f"#{x['id']} {x['name']} {x['phone']}: {x['issue'][:60]}" for x in ts) if ts else "مفيش تذاكر مفتوحة.")]
        mm = re.match(r"/close\s+(-?\d+)", t)
        if mm:
            cid = int(mm.group(1))
            self.db.set_handoff(cid, "closed", "أغلقه الموظف")
            _, data = self.db.get_session(cid)
            self.db.save_session(cid, "IDLE", data)
            self.db.log(cid, "bot", "[الموظف أنهى المحادثة]")
            return [Out(cid, "تم إنهاء المحادثة مع الموظف. شكرًا لك! أقدر أساعدك في حاجة تانية؟", MENU), Out(sid, f"تم إغلاق #{cid}.")]
        cid, body = None, None
        mm = re.match(r"/reply\s+(-?\d+)\s+(.+)", t, re.S)
        if mm:
            cid, body = int(mm.group(1)), mm.group(2).strip()
        elif m.reply_to_text:
            r = re.search(r"#(-?\d+)", m.reply_to_text)
            if r:
                cid, body = int(r.group(1)), t
        if cid is None:
            return [Out(sid, "الأوامر: /reply <id> <نص> ، /close <id> ، /open ، /tickets\nأو اعمل Reply على رسالة العميل.")]
        state, _ = self.db.get_session(cid)
        if state != "HUMAN":
            return [Out(sid, f"العميل #{cid} مش في وضع التحويل حاليًا.")]
        self.db.log(cid, "staff", body)
        return [Out(cid, f"👤 موظف الدعم: {body}", [["/bot"]])]
