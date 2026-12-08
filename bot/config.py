import os
from dataclasses import dataclass, field


def _load_dotenv(path=".env"):
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass
class Config:
    telegram_token: str = ""
    staff_chat_id: int = 0
    db_path: str = "data/bot.sqlite3"
    kb_dir: str = "data/kb"
    company_name: str = "متجر سحاب"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    min_score: float = 0.35
    top_k: int = 3

    @classmethod
    def from_env(cls):
        _load_dotenv()
        g = os.environ.get
        return cls(
            telegram_token=g("TELEGRAM_BOT_TOKEN", ""),
            staff_chat_id=int(g("STAFF_CHAT_ID", "0") or 0),
            db_path=g("DB_PATH", "data/bot.sqlite3"),
            kb_dir=g("KB_DIR", "data/kb"),
            company_name=g("COMPANY_NAME", "متجر سحاب"),
            llm_api_key=g("LLM_API_KEY", ""),
            llm_base_url=g("LLM_BASE_URL", "https://api.openai.com/v1"),
            llm_model=g("LLM_MODEL", "gpt-4o-mini"),
            min_score=float(g("MIN_SCORE", "0.35")),
            top_k=int(g("TOP_K", "3")),
        )
