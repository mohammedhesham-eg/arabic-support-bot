"""RAG بسيط: تقطيع ملفات Markdown ثم بحث BM25 على نص عربي مطبّع. لا يحتاج أي خدمة خارجية."""
import glob
import math
import os
import re
from collections import Counter
from dataclasses import dataclass

from .arabic import tokens


@dataclass
class Chunk:
    source: str
    title: str
    text: str


@dataclass
class Hit:
    chunk: Chunk
    score: float      # BM25 خام
    confidence: float  # 0..1 نسبة كلمات السؤال المطابقة موزونة


def load_chunks(kb_dir: str):
    chunks = []
    for path in sorted(glob.glob(os.path.join(kb_dir, "*.md"))):
        name = os.path.basename(path)
        with open(path, encoding="utf-8") as f:
            body = f.read()
        doc_title = name
        m = re.match(r"#\s+(.+)", body)
        if m:
            doc_title = m.group(1).strip()
        parts = re.split(r"(?m)^##\s+", body)
        for part in parts[1:]:
            title, _, text = part.partition("\n")
            text = text.strip()
            if text:
                chunks.append(Chunk(name, f"{doc_title} - {title.strip()}", text))
    return chunks


class Retriever:
    def __init__(self, chunks, k1=1.5, b=0.75):
        self.chunks = chunks
        self.k1, self.b = k1, b
        # العنوان يتكرر مرتين ليأخذ وزناً أعلى
        self.docs = [Counter(tokens(c.title + " " + c.title + " " + c.text)) for c in chunks]
        self.lens = [sum(d.values()) for d in self.docs]
        self.avg = (sum(self.lens) / len(self.lens)) if chunks else 0
        df = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(chunks)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    @classmethod
    def from_dir(cls, kb_dir):
        return cls(load_chunks(kb_dir))

    def search(self, query: str, k: int = 3):
        q = tokens(query)
        if not q or not self.chunks:
            return []
        unseen = max(self.idf.values(), default=1.0)  # كلمة غير موجودة في الملفات تخفّض الثقة
        total_idf = sum(self.idf.get(t, unseen) for t in set(q)) or 1.0
        hits = []
        for i, d in enumerate(self.docs):
            score, matched = 0.0, 0.0
            for t in set(q):
                f = d.get(t, 0)
                if not f:
                    continue
                idf = self.idf[t]
                matched += idf
                score += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.lens[i] / self.avg))
            if score > 0:
                hits.append(Hit(self.chunks[i], score, min(1.0, matched / total_idf)))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:k]
