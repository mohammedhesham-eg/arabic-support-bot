"""عميل اختياري لأي API متوافق مع OpenAI. لو مفيش مفتاح أو حصل خطأ يرجع None والبوت يستخدم الـ fallback."""
import json
import logging
import urllib.request

log = logging.getLogger(__name__)

SYSTEM = (
    "أنت مساعد خدمة عملاء لشركة {company}. أجب بالعربية بلهجة مهذبة ومختصرة، "
    "اعتمادًا فقط على المقتطفات المعطاة. لو الإجابة غير موجودة فيها قل بوضوح إنك لا تعرف "
    "واعرض تحويل العميل لموظف. لا تخترع أسعارًا أو سياسات."
)


class LLM:
    def __init__(self, api_key, base_url, model, company, timeout=20):
        self.api_key, self.base_url, self.model = api_key, base_url.rstrip("/"), model
        self.company, self.timeout = company, timeout

    @property
    def enabled(self):
        return bool(self.api_key)

    def answer(self, question: str, passages) -> "str | None":
        if not self.enabled:
            return None
        ctx = "\n\n".join(f"[{p.title}]\n{p.text}" for p in passages)
        body = {
            "model": self.model,
            "temperature": 0.2,
            "messages": [
                {"role": "system", "content": SYSTEM.format(company=self.company)},
                {"role": "user", "content": f"المقتطفات:\n{ctx}\n\nسؤال العميل: {question}"},
            ],
        }
        req = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.load(r)["choices"][0]["message"]["content"].strip()
        except Exception as e:  # أي فشل = fallback
            log.warning("LLM failed, using fallback: %s", e)
            return None
