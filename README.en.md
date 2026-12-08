# Arabic Support Bot (Telegram)

A customer-support bot for a demo online store ("Sahab Store"), written in Arabic. It answers from the
company's own knowledge base with retrieval, collects customer details step by step, and hands the
conversation to a human when it should. Everything is stored in SQLite.

- **Retrieval over the company files.** Markdown files in `data/kb/` are split on `##` headings and
  searched with BM25 over normalised Arabic (diacritics, alef/ya/ta-marbuta, Arabic-Indic digits,
  light stemming, Egyptian stopwords). Below the confidence threshold the bot says it does not know
  instead of guessing, and after two misses it offers a handoff.
- **Clear fallback.** With no `LLM_API_KEY` the reply is the matched passage plus its source. With a
  key the passages go to any OpenAI-compatible API for phrasing; any error falls back.
- **Step-by-step intake:** name, Egyptian mobile number (validated and normalised), problem
  description, review and confirm, then a ticket number. `/cancel` at any step.
- **Human handoff** with `/human` or phrases like "عايز موظف"; staff reply with `/reply <id> text`.
- **State survives restarts:** `sessions`, `messages`, `tickets`, `handoffs`.

```bash
python -m bot cli      # console conversation, type "staff: /open" to simulate staff
python -m unittest -v
python -m bot          # with TELEGRAM_BOT_TOKEN in .env
```

The Arabic README (`README.md`) is the original.
