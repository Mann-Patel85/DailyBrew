# CLAUDE.md

Daily Brew is a D2C coffee company (India) selling cold brew, coffee beans and instant
coffee online. This repo holds two tools:

- **brew_buddy/**: Brew Buddy, the customer-facing AI assistant, made cheaper without
  making answers worse, with numbers to prove it.
- **tool_where_is_my_order/**: an internal support tool for order lookup, suggested
  ticket replies and flags.

## Working rules (from the project owner)

- **API cost must stay $0.** Use only free-tier models from Gemini and Groq. Keys live in
  `.env` at the repo root (`GEMINI_API_KEY`, `GROQ_API_KEY`). Never print, log or commit them.
- **Do nothing extra without consent.** Build exactly what the task asks; propose add-ons,
  don't build them. Finish the current task, then wait for the next one.
- **No hallucinated facts.** KB entries and bot answers must be real/verifiable. Company
  facts come only from the KB; never invent prices, offers, policies or timelines.
- Before quoting model prices or other external facts, look them up; don't answer from memory.
- Test what you build and report results honestly (including failures and quota issues).

## Structure

```
.env                      API keys (gitignored)
requirements.txt          google-genai, python-dotenv, requests
README.md                 baseline vs. optimised comparison table + cost formula
brew_buddy/
  kb/kb-001.txt ...       one .txt file per KB entry (id / topic / text format)
  baseline.py             the naive version: whole KB in every prompt
  brew_buddy.py           optimised version: retrieval + model routing + skip-LLM path
  eval/questions.txt      15 eval questions (incl. medical, off-topic, angry, Hinglish, not-in-KB)
  eval/expected.md        one line per question: what a good answer must contain
  eval/hand_scores.json   hand marks (1/0) tied to a specific results file
  eval/measure.py         builds the comparison table; --judge adds LLM-judge scores
  eval/results/           every run's output (timestamped)
  .cache/                 cached KB embeddings (gitignored)
tool_where_is_my_order/
  generate_orders.py      builds data/orders.csv (1,000 rows) + data/tickets.csv (20 rows)
  data/                   orders.csv, tickets.csv
  core.py                 search, flags, reply templates (no web code)
  app.py                  stdlib web server (http://127.0.0.1:8000)
  index.html              the single page: Search / Open tickets / Flags
```

## How to run

```
pip install -r requirements.txt

cd brew_buddy
python baseline.py              # -> eval/results/results_baseline_<timestamp>.json
python brew_buddy.py            # -> eval/results/results_brew_buddy_<timestamp>.json
python eval/measure.py          # table from the latest run of each
python eval/measure.py --judge  # + LLM judge (uses scarce free quota; run sparingly)

cd tool_where_is_my_order
python generate_orders.py       # deterministic (seed 42); regenerates data/
python app.py                   # open http://127.0.0.1:8000
```

`baseline.py` uses relative paths, so run it from inside `brew_buddy/`.
On Windows, set `PYTHONIOENCODING=utf-8` when printing answers to the console.

## Brew Buddy conventions

- **Keep baseline.py and brew_buddy.py separate.** `baseline.py` is the owner's starter
  code; only `call_llm` (and the minimal fixes noted below) were filled in. All
  optimisations go in `brew_buddy.py`.
- **Models:**
  - baseline: Groq `openai/gpt-oss-120b` primary, `gemini-3.5-flash-lite` secondary.
  - brew_buddy cheap tier: `gemini-3.5-flash-lite` → `openai/gpt-oss-20b` → `openai/gpt-oss-120b`.
  - brew_buddy strong tier: `openai/gpt-oss-120b` → `gemini-3.6-flash` → `gemini-3.5-flash-lite`.
  - `llama-3.1-8b-instant` / `llama-3.3-70b-versatile` are not available on this Groq key.
- **Fallback without delay.** If a model fails (503, 429...), move to the next one
  immediately. Gemini's built-in retries are disabled (`HttpRetryOptions(attempts=1)`).
  baseline waits 20 s only when both providers fail.
- **Routing** (in priority order): medical (kb-003 always included) → complaint/angry →
  order-status (fixed reply, no LLM call) → Hinglish → standard. Strong model for
  medical/complaint/Hinglish, cheap model for standard.
- **Retrieval:** top 3 KB entries via `gemini-embedding-001`; keyword fallback.
- **Hinglish questions must be answered only in Hinglish** (Roman script), English ones in English.
- **Never overwrite results.** Every run writes a new timestamped file in `eval/results/`.
- **Answer rules:** never give medical advice or limits (refer to a doctor), never promise
  refunds/replacements/timelines, collect the order number and hand over to support, no
  internal KB ids or rule text in answers, decline off-topic questions.
- KB entries kb-016, kb-018, kb-019 contain support-policy assumptions the owner should confirm.

## Where Is My Order conventions

- Standard library only; no new dependencies.
- Search by phone (any common format), order ID or AWB → all of the customer's orders,
  newest first.
- Suggested replies are status-based templates (support edits them before sending);
  delivery times follow kb-004 (ships in 1–2 business days, delivered in 3–7).
- Delayed flag = shipped/out_for_delivery and more than 7 days old. Counted from `created_at`
  because orders.csv has no ship date.
- `generate_orders.py` keeps the owner's 4 sample orders and 2 sample tickets verbatim.
  Tickets stay at 15–20 rows. Each ticket matches the customer's latest order.

## Free-tier limits to keep in mind

- `gemini-3.6-flash`: 20 requests/day. Groq `gpt-oss-120b`: low tokens-per-minute (the
  baseline's ~1,500-token prompts hit 429s). Expect fallbacks during full runs.
