import os
import tempfile
import unittest

from bot.arabic import normalize, tokens
from bot.config import Config
from bot.db import DB
from bot.engine import Engine, Incoming, normalize_phone
from bot.rag import Retriever

KB = os.path.join(os.path.dirname(__file__), "..", "data", "kb")
STAFF = 9000


def make(staff=STAFF, db=None, llm=None):
    cfg = Config(staff_chat_id=staff, kb_dir=KB, llm_api_key="")
    e = Engine(cfg, db or DB(":memory:"), Retriever.from_dir(KB), llm)
    return e


def say(e, cid, text, **kw):
    return e.handle(Incoming(cid, text, "أحمد", **kw))


def texts(outs, cid=None):
    return "\n".join(o.text for o in outs if cid is None or o.chat_id == cid)


class ArabicTests(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(normalize("إِسْتِرْجَاع"), "استرجاع")
        self.assertEqual(normalize("مدرسة"), "مدرسه")
        self.assertEqual(normalize("٠١٠"), "010")

    def test_tokens_stem_and_stopwords(self):
        self.assertIn(tokens("الشحن")[0], tokens("شحن"))
        self.assertNotIn("في", tokens("في الشحن"))


class PhoneTests(unittest.TestCase):
    def test_valid(self):
        for raw in ["01012345678", "+201012345678", "00201112345678", "٠١٠١٢٣٤٥٦٧٨", "010 1234 5678"]:
            self.assertIsNotNone(normalize_phone(raw), raw)

    def test_invalid(self):
        for raw in ["12345", "01312345678", "abc", "0101234567"]:
            self.assertIsNone(normalize_phone(raw), raw)


class RagTests(unittest.TestCase):
    def setUp(self):
        self.r = Retriever.from_dir(KB)

    def top(self, q):
        h = self.r.search(q, 1)
        return h[0].chunk.title if h else None

    def test_questions_hit_right_doc(self):
        cases = {
            "كام مصاريف الشحن للقاهرة؟": "مصاريف الشحن",
            "ينفع استرجع المنتج بعد أسبوع؟": "الاسترجاع",
            "هل في تقسيط؟": "التقسيط",
            "الضمان بتاع الجهاز كام سنة": "الضمان",
            "ينفع استرجع بعد اسبوع؟": "الاسترجاع",
            "مواعيد شغلكم ايه": "مواعيد",
            "اقدر ادفع بفودافون كاش؟": "طرق الدفع",
        }
        for q, frag in cases.items():
            t = self.top(q)
            self.assertIsNotNone(t, q)
            self.assertIn(frag, t, q)

    def test_out_of_scope_questions_rejected(self):
        for q in ["سعر الدولار النهاردة", "مين فاز بالدوري", "احسن مطعم في القاهرة"]:
            h = self.r.search(q, 1)
            self.assertTrue(not h or h[0].confidence < 0.35, q)

    def test_unrelated_low_confidence(self):
        h = self.r.search("مين فاز بكاس العالم", 1)
        self.assertTrue(not h or h[0].confidence < 0.35)


class FlowTests(unittest.TestCase):
    def test_greeting_and_rag_answer(self):
        e = make()
        self.assertIn("أهلاً", texts(say(e, 1, "السلام عليكم")))
        out = texts(say(e, 1, "الشحن بكام للقاهرة؟"))
        self.assertIn("٦٠ جنيه", out)

    def test_fallback_when_unknown_then_offer_human(self):
        e = make()
        self.assertIn("معنديش", texts(say(e, 1, "عايز اعرف حالة الطقس")))
        self.assertIn("موظف بشري", texts(say(e, 1, "وايه اسعار الذهب")))

    def test_ticket_flow_full(self):
        e = make()
        say(e, 5, "عايز اسجل شكوى")
        self.assertEqual(e.db.get_session(5)[0], "ASK_NAME")
        self.assertIn("اسم", texts(say(e, 5, "12")))  # اسم غير صالح
        say(e, 5, "محمد علي")
        self.assertIn("مظبوط", texts(say(e, 5, "123")))  # رقم غير صالح
        say(e, 5, "+201012345678")
        say(e, 5, "الطلب رقم 4455 وصل مكسور")
        self.assertEqual(e.db.get_session(5)[0], "CONFIRM")
        outs = say(e, 5, "نعم")
        t = e.db.tickets()
        self.assertEqual(len(t), 1)
        self.assertEqual((t[0]["name"], t[0]["phone"]), ("محمد علي", "01012345678"))
        self.assertTrue(any(o.chat_id == STAFF and "تذكرة" in o.text for o in outs))
        self.assertEqual(e.db.get_session(5)[0], "IDLE")

    def test_ticket_cancel_and_decline(self):
        e = make()
        say(e, 6, "/ticket")
        say(e, 6, "/cancel")
        self.assertEqual(e.db.get_session(6)[0], "IDLE")
        say(e, 6, "/ticket"); say(e, 6, "سارة"); say(e, 6, "01512345678"); say(e, 6, "مشكلة في الفاتورة")
        say(e, 6, "لا")
        self.assertEqual(e.db.tickets(), [])

    def test_human_handoff_both_directions(self):
        e = make()
        outs = say(e, 7, "عايز اكلم موظف")
        self.assertTrue(any(o.chat_id == STAFF and "#7" in o.text for o in outs))
        self.assertEqual(e.db.get_session(7)[0], "HUMAN")
        # رسالة العميل تتحول للموظف ولا يرد البوت
        outs = say(e, 7, "الطلب متأخر")
        self.assertEqual([o.chat_id for o in outs], [STAFF])
        # رد الموظف بالأمر
        outs = e.handle(Incoming(STAFF, "/reply 7 هراجع الطلب حالًا"))
        self.assertEqual(outs[0].chat_id, 7)
        self.assertIn("هراجع", outs[0].text)
        # رد الموظف بالـ Reply
        outs = e.handle(Incoming(STAFF, "شكرًا لانتظارك", reply_to_text="💬 #7 أحمد: الطلب متأخر"))
        self.assertEqual(outs[0].chat_id, 7)
        # إغلاق
        e.handle(Incoming(STAFF, "/close 7"))
        self.assertEqual(e.db.get_session(7)[0], "IDLE")
        self.assertEqual(e.db.handoffs("open"), [])
        roles = [h["role"] for h in e.db.history(7)]
        self.assertIn("staff", roles)

    def test_customer_returns_to_bot(self):
        e = make()
        say(e, 8, "/human")
        say(e, 8, "/bot")
        self.assertEqual(e.db.get_session(8)[0], "IDLE")

    def test_handoff_without_staff_creates_ticket_flow(self):
        e = make(staff=0)
        t = texts(say(e, 9, "عايز موظف"))
        self.assertIn("مفيش موظف", t)
        self.assertEqual(e.db.get_session(9)[0], "ASK_NAME")

    def test_staff_cannot_reply_to_non_handoff_user(self):
        e = make()
        out = e.handle(Incoming(STAFF, "/reply 77 هاي"))
        self.assertEqual(out[0].chat_id, STAFF)

    def test_state_persists_across_restart(self):
        path = os.path.join(tempfile.mkdtemp(), "t.sqlite3")
        e1 = make(db=DB(path))
        say(e1, 11, "/ticket"); say(e1, 11, "هبة")
        e2 = make(db=DB(path))  # "إعادة تشغيل"
        self.assertEqual(e2.db.get_session(11)[0], "ASK_PHONE")
        self.assertIn("الخطوة ٣/٣", texts(say(e2, 11, "01234567890")))
        self.assertGreaterEqual(len(e2.db.history(11)), 4)

    def test_llm_used_when_available_and_fallback_on_failure(self):
        class Fake:
            enabled = True
            def answer(self, q, p): return "رد من النموذج"
        class Broken(Fake):
            def answer(self, q, p): return None
        self.assertEqual(texts(say(make(llm=Fake()), 1, "ما هي مدة الضمان؟")), "رد من النموذج")
        self.assertIn("سنتين", texts(say(make(llm=Broken()), 1, "ما هي مدة الضمان؟")))


if __name__ == "__main__":
    unittest.main()
