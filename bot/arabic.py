"""معالجة النص العربي: تطبيع وتقطيع وتجذيع خفيف (بدون مكتبات خارجية)."""
import re

_DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_TOKEN = re.compile(r"[\u0621-\u064Aa-zA-Z0-9]+")

STOPWORDS = set("""
في من على الى عن مع هل ما ماذا ايه ايش اي هو هي هم انا انت احنا هذا هذه هذي ده دي دا
ان انه انها كان كانت يكون لو او ثم لكن بس كده كدا يعني عايز عاوز عايزه اريد ابغي ممكن
لي لك له لها لنا بتاع بتاعت فيه فيها عند عندي عندكم لما يا لا لم لن قد كل
بعد قبل خلال ينفع اقدر ازاي كيف امتي متي وين فين اين كام كم بكام
""".split())

_PREFIXES = ("وبال", "وال", "بال", "كال", "فال", "لل", "ال", "وب", "ول", "و", "ب", "ل")
_SUFFIXES = ("ات", "ون", "ين", "ان", "ها", "هم", "كم", "نا", "ي", "ه")


def normalize(text: str) -> str:
    text = text.translate(_AR_DIGITS)
    text = _DIACRITICS.sub("", text).replace("\u0640", "")
    text = re.sub("[إأآٱ]", "ا", text)
    text = text.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    return text.lower()


def stem(word: str) -> str:
    if not re.match(r"[\u0621-\u064A]", word):
        return word
    for p in _PREFIXES:
        if word.startswith(p) and len(word) - len(p) >= 3:
            word = word[len(p):]
            break
    for s in _SUFFIXES:
        if word.endswith(s) and len(word) - len(s) >= 3:
            word = word[: -len(s)]
            break
    # حذف الألف الوسطية يوحّد صيغ مثل استرجاع/استرجع وشحنات/شحنت
    return word[0] + word[1:].replace("ا", "") if len(word) > 3 else word


def tokens(text: str, drop_stop: bool = True):
    out = []
    for w in _TOKEN.findall(normalize(text)):
        if drop_stop and w in STOPWORDS:
            continue
        w = stem(w)
        if len(w) > 1 or w.isdigit():
            out.append(w)
    return out


def has_any(text: str, phrases) -> bool:
    n = normalize(text)
    return any(normalize(p) in n for p in phrases)
