# AI Notes

This document records three real mistakes or weak defaults from Claude Code that I caught
while building **Brew Buddy** and **Where Is My Order**, and one decision where I overruled
the AI's approach. Every item can be traced in the exported session log in
[`ai-logs/`](ai-logs/).

---

## Part 1: Three AI mistakes and how they were fixed

### 1. New code mixed into `baseline.py`, plus a hidden 15-second retry stall

- **Context:** In Task 2, I gave Claude Code the starter `baseline.py` and asked it only to
  plug a Gemini/Groq provider into `call_llm`, so the untouched baseline could be benchmarked
  against the optimised version.
- **What went wrong:**
  - Instead of filling in just `call_llm`, it rewrote the starter code: it added a `model`
    field to the results, changed how file paths and the output location work, and split
    the provider logic into new helper functions. The baseline was no longer the baseline.
  - The Gemini call also kept the `google-genai` SDK's default retry policy (5 attempts with
    exponential backoff). Every Gemini `503` therefore stalled for about 15 seconds per
    question before falling back to Groq, which made full runs very slow.
- **How I caught it:** I reviewed `baseline.py` against the code I had provided and saw it no
  longer matched. Later, full runs were visibly slow whenever Gemini was overloaded.
- **Fix:**
  - I had the AI restore `baseline.py` to my starter code, with only `call_llm` filled in, and
    move all new logic into a separate `brew_buddy.py`.
  - I asked that a failure fall through to the backup provider immediately. The AI traced the
    stall to the SDK default and set `HttpRetryOptions(attempts=1)` in both files.

### 2. Hinglish questions answered in English, and English answered in Hinglish

- **Context:** Brew Buddy must handle Hinglish customer queries such as *"cold brew kitne din
  chalega fridge mein kholne ke baad?"* and *"instant coffee se cold coffee kaise banaye?"*.
- **What went wrong:**
  - The original prompt had no language rule, so Hinglish questions got English answers, even
    though retrieval found the right KB entries (`kb-001`, `kb-006`).
  - After a generic "reply in the customer's language" rule was added, the cheap model went
    the other way on the first optimised run: it answered the English off-topic question
    (#11, IPL) in Hinglish. The model was being left to guess the language.
- **How it was caught:**
  - I spotted the English replies to Hinglish questions in the JSON files in `eval/results/`.
  - The IPL flip showed up when grading the run against `eval/expected.md`.
- **Fix:** Language is now decided in code, not by the model.
  - `is_hinglish()` detects Hinglish with a lexicon of common Hindi words written in Roman
    script.
  - The router then gives the model one explicit instruction: reply **only in Hinglish
    (Roman script)** or **only in English**.
  - Later testing found that *"kya aap decaf bechte ho?"* slipped through, so the lexicon was
    expanded, while making sure plain English questions are not flagged.
  - All 15 eval questions now get replies in the right language.

### 3. Results saved to the wrong folder and overwritten on every run

- **Context:** I was running `baseline.py` and `brew_buddy.py` repeatedly to compare prompt
  and routing changes. I needed every run preserved in `brew_buddy/eval/results/`.
- **What went wrong:**
  - After the split, `baseline.py` still wrote `results_baseline.json` into the `brew_buddy/`
    folder instead of `eval/results/`.
  - Both scripts wrote to a fixed filename in `"w"` mode, so each new run silently replaced
    the previous one.
- **How I caught it:** `results_baseline.json` kept appearing in the wrong folder, and earlier
  runs disappeared.
- **Fix:**
  - Both scripts now save to `eval/results/` with a timestamp in the name
    (`results_baseline_YYYYMMDD_HHMMSS.json`, `results_brew_buddy_YYYYMMDD_HHMMSS.json`).
  - The files are opened in exclusive-create (`"x"`) mode, so an existing result can never be
    overwritten. Every experiment is kept as an audit trail.

---

## Part 2: One decision made against the AI's approach

### The Hinglish language rule also goes into `baseline.py`

- **What the AI did:** When I asked for Hinglish-only replies, it added the language rule to
  `brew_buddy.py` only. It deliberately left `baseline.py` on my original prompt, reasoning
  that *"`baseline.py` keeps your original prompt so the comparison stays fair."*
- **Why I overruled it:**
  - Replying in the customer's language is a basic product requirement, not an optimisation.
    A baseline that answers Hinglish customers in English is broken, not fair.
  - With the rule in only one version, the comparison would mix two effects: the cost levers
    (retrieval, routing, skipping the LLM) and a language fix. The quality difference
    could no longer be credited to the optimisations.
- **Result:**
  - Both versions now follow the same language rule, so the comparison isolates the cost
    work.
  - Input tokens per question dropped **69%** (1,505 → 471 on average).
  - Estimated cost per 1,000 questions dropped **55%** (₹52.57 → ₹23.71).
  - Good answers went from **13/15 to 14/15**.
  - See [README.md](README.md) for the full table and cost formula.

### Context: model choices I made along the way 

- **Provider priority:** I started with `gemini-3.6-flash` as the primary model, then switched
  to `gemini-3.5-flash-lite`, and finally made Groq `openai/gpt-oss-120b` primary with Gemini
  as the immediate fallback. Later testing confirmed the switch away from Gemini was right:
  - `gemini-3.6-flash` returned frequent `503 UNAVAILABLE` errors and allows only 20 requests
    a day on the free tier.
  - `gemini-3.5-flash-lite` costs more per output token ($2.50 / 1M) than `gpt-oss-120b`
    ($0.71 / 1M).
- **Two-tier routing:** I specified the routing.
  - Standard product, brewing and storage questions go to a cheap model:
    `gemini-3.5-flash-lite`, falling back to `gpt-oss-20b`.
  - Medical (`kb-003`), complaint and Hinglish questions go to the strong model,
    `gpt-oss-120b`.
  - Plain order-status questions skip the LLM entirely (0 tokens).
  - The Llama models I first named are not available on our Groq key, so the AI substituted
    these.
