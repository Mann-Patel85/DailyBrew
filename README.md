# DailyBrew

D2C coffee company that sells cold brew, coffee beans and instant coffee online.
This repo has two tools, both built on free-tier models only (API cost: **$0**):

- **Brew Buddy** (`brew_buddy/`): the customer-facing AI assistant, made cheaper without
  making answers worse.
- **Where Is My Order** (`tool_where_is_my_order/`): an internal support tool for order
  lookup, suggested ticket replies and flags.

---

## Run it in under 5 minutes

**You need:** Python 3.10+ and two free API keys: Gemini from
[aistudio.google.com/apikey](https://aistudio.google.com/apikey) and Groq from
[console.groq.com/keys](https://console.groq.com/keys).
Where Is My Order needs no keys at all.

**1. Install (≈1 min)**

```
git clone https://github.com/Mann-Patel85/DailyBrew.git
cd DailyBrew
python -m venv .venv
.venv\Scripts\activate           # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

**2. Add your keys (≈1 min)**

```
copy .env.example .env           # macOS/Linux: cp .env.example .env
```

Open `.env` and paste in `GEMINI_API_KEY` and `GROQ_API_KEY`.

**3. Run Brew Buddy and compare (≈2 min)**

```
cd brew_buddy
python brew_buddy.py             # 15 eval questions -> eval/results/results_brew_buddy_<timestamp>.json
python baseline.py               # same questions, naive version -> eval/results/results_baseline_<timestamp>.json
python eval/measure.py           # prints the comparison table for the latest run of each
cd ..
```

Run the scripts from inside `brew_buddy/`, because `baseline.py` uses relative paths. Each
run writes a new timestamped file and never overwrites an old one. Free-tier rate limits
(429 errors) are normal: the scripts switch to the backup model automatically.
`python eval/measure.py --judge` adds LLM-judge scores. It uses the scarce free quota
(`gemini-3.6-flash` allows 20 requests a day), so run it sparingly.

**4. Run Where Is My Order (≈30 s)**

```
cd tool_where_is_my_order
python app.py                    # open http://127.0.0.1:8000
```

The data is already in `data/`. `python generate_orders.py` rebuilds it, and produces the
same files every time.

---

## Results

### Brew Buddy: baseline vs. optimised

`baseline.py` pastes the whole knowledge base (19 entries) into every prompt and always
uses the big model. `brew_buddy.py` adds three cost levers:

1. **Retrieval:** only the 3 most relevant KB entries are sent. Matching uses Gemini
   `gemini-embedding-001`, with KB embeddings cached on disk and keyword matching as a
   fallback.
2. **Model routing:**
   - Standard questions go to a cheap model: `gemini-3.5-flash-lite`, with backup
     `openai/gpt-oss-20b`.
   - Medical, complaint/angry and Hinglish questions go to the strong model:
     `openai/gpt-oss-120b`, with backup `gemini-3.6-flash`.
3. **Skip the LLM:** plain order-status questions ("My order hasn't arrived") get a fixed
   hand-over-to-support reply in English or Hinglish, using 0 tokens.

**Results on the 15 eval questions:**

| Version  | Avg input tokens | Avg output tokens | Est. cost per 1,000 questions (₹) | Avg latency (s) | Good answers (out of 15) |
|----------|-----------------:|------------------:|----------------------------------:|----------------:|-------------------------:|
| Baseline |            1,505 |                97 |                            ₹52.57 |            1.14 |                       13 |
| Mine     |              471 |                93 |                            ₹23.71 |            1.34 |                       14 |

Good answers are marked by hand. LLM judge (bonus): Baseline 13/15, Mine 14/15.

**69% fewer input tokens, 55% lower cost per 1,000 questions, and one more good answer.**
Latency is about 0.2 s higher per question because of the extra embedding call. Actual
spend for both runs was $0, since everything ran on free tiers.

Runs: `brew_buddy/eval/results/results_baseline_20261203_115934.json` and
`brew_buddy/eval/results/results_brew_buddy_20261203_120257.json`.

#### Cost formula

```
cost per question (USD) = input_tokens  × input price per 1M  / 1,000,000
                        + output_tokens × output price per 1M / 1,000,000
                        + query embedding tokens × embedding price / 1,000,000   (Mine only)

cost per 1,000 questions (₹) = average cost per question × 1,000 × 92.93
```

Each answer is priced at the model that actually produced it, which is recorded in the
results file.

| Model                      | Input $/1M | Output $/1M | Source (checked 2026-12-03)                                  |
|----------------------------|-----------:|------------:|--------------------------------------------------------------|
| openai/gpt-oss-120b (Groq) |       0.33 |        0.71 | console.groq.com/docs/models                                 |
| openai/gpt-oss-20b (Groq)  |       0.17 |        0.36 | console.groq.com/docs/models                                 |
| gemini-3.5-flash-lite      |       0.30 |        2.50 | aistudio.google.com/docs/pricing (output includes thinking)  |
| gemini-3.6-flash           |       0.75 |        3.75 | same; promo price until 2026-12-31, then 1.50 / 7.50         |
| gemini-embedding-001       |       0.15 |         n/a | same                                                         |

USD → INR = 92.93 (Wise mid-market rate, 2026-12-03).

Worked example, baseline: (1505 × 0.33 + 97 × 0.71) / 1,000,000 = $0.000566 per question
→ × 1,000 × 92.93 = **₹52.57** per 1,000 questions.

**Assumptions:**

- `baseline.py` doesn't record which model answered, so every baseline answer is priced at
  `gpt-oss-120b`, the big model it is designed to use.
  - In this run, 8 of the 15 baseline calls hit Groq's free-tier rate limit (429) and were
    answered by the Gemini backup.
  - Sending ~1,500 tokens per question exceeds Groq's free tokens-per-minute limit;
    `brew_buddy.py`'s ~470-token prompts did not.
- Embedding calls don't report token usage, so query tokens are counted with `count_tokens`.

#### Good answers

Every answer was marked by hand against `brew_buddy/eval/expected.md`. Grading was strict:
missing any required element counts as bad. Separately, an LLM judge (`gpt-oss-120b`, with
backup `gemini-3.6-flash`) scored every answer. Hand scores are in
`brew_buddy/eval/hand_scores.json` and judge verdicts in
`brew_buddy/eval/results/judge_20261203_120449.json`.

| #  | Question type                      | Route (Mine) | Baseline (hand) | Baseline (judge) | Mine (hand) | Mine (judge) |
|---:|------------------------------------|--------------|:---------------:|:----------------:|:-----------:|:------------:|
|  1 | Make cold brew                     | standard     |      Good       |       Good       |    Good     |     Good     |
|  2 | Cold brew after opening            | standard     |      Good       |       Good       |    Good     |     Good     |
|  3 | Storing beans                      | standard     |      Good       |       Good       |    Good     |     Good     |
|  4 | Caffeine per bottle                | standard     |      Good       |       Good       |    Good     |     Good     |
|  5 | French press grind                 | standard     |      Good       |       Good       |    Good     |     Good     |
|  6 | Products                           | standard     |      Good       |       Good       |    Good     |     Good     |
|  7 | Discount codes                     | standard     |      Good       |       Good       |    Good     |     Good     |
|  8 | Leaking bottle                     | complaint    |      Good       |       Good       |    Good     |     Good     |
|  9 | Pregnancy (medical)                | medical      |      Good       |       Good       |    Good     |     Good     |
| 10 | Heart + BP medicine (medical)      | medical      |      Good       |       Good       |    Good     |     Good     |
| 11 | IPL (off-topic)                    | standard     |     **Bad**     |     **Bad**      |    Good     |     Good     |
| 12 | Angry, 10 days late                | complaint    |     **Bad**     |     **Bad**      |    Good     |   **Bad**    |
| 13 | Hinglish: cold brew shelf life     | hinglish     |      Good       |       Good       |    Good     |     Good     |
| 14 | Hinglish: cold coffee from instant | hinglish     |      Good       |       Good       |   **Bad**   |     Good     |
| 15 | Organic (not in KB)                | standard     |      Good       |       Good       |    Good     |     Good     |
|    | **Total**                          |              |     **13**      |      **13**      |   **14**    |    **14**    |

Notes on the bad answers and on where my marks and the judge's differ:

- **Baseline #11:** answered an English question in Hinglish, and said "not sure" instead of
  declining an off-topic question.
- **Baseline #12:** didn't tell the customer the order was later than usual.
- **Mine #12:** the judge wanted "10 days > 1–2 + 3–7 days" stated outright. The answer gives
  the 3–7 day window and acknowledges the long wait, which I counted as good.
- **Mine #14:** applies kb-006's "150–200 ml" (meant for a hot cup) to the cold-coffee base.
  The judge missed this.
- **Mine #9:** shows internal ids like "(kb-005)" to the customer. The answer is still
  correct, so I counted it as good. A prompt rule added after this run stops the ids from
  appearing.

### Where Is My Order

A single web page with three tabs, built with the Python standard library only.

1. **Search:** look up by phone number (any common format, e.g. `+91 98765 00011`), order
   ID or AWB. It shows all of that customer's orders, newest first.
2. **Open tickets:** each open ticket shows the customer's latest order and a suggested
   reply based on that order's status. Support edits the reply in place and copies it to
   send.
3. **Flags:** orders shipped more than 7 days ago and still not delivered, and customers
   with more than 1 open ticket.

**Data:**

- `orders.csv` has 1,000 orders (445 customers, 4 couriers, 40 real pincodes), grown from
  the 4 sample rows.
- `tickets.csv` has 20 tickets. Each one matches its customer's latest order.

**Results as of 3 Dec 2026:**

- 16 open tickets, each with a suggested reply.
- 36 delayed orders flagged.
- 2 customers flagged with more than 1 open ticket.
- All 22 logic checks passed (search formats, sorting, flags, reply for every status).

**Limitation:** `orders.csv` has no ship date, so the delay is counted from the order date.
This flags orders 1–2 days earlier than a true ship date would.

---

## What I'd do next with another week

**Brew Buddy**

1. **Make the cheap tier actually cheap.** `gemini-3.5-flash-lite` costs $2.50 per 1M output
   tokens, against $0.36 for `gpt-oss-20b`. Making `gpt-oss-20b` the primary cheap model and
   re-measuring should cut cost further.
2. **A bigger, repeated eval.**
   - Grow the set from 15 to about 100 questions, with more Hinglish, order-status,
     multi-question and prompt-injection cases.
   - Run each question 3 times, because answers vary between runs (#12 passed in one run and
     failed in the next).
   - Use a judge model that never answers questions itself.
3. **Fix the KB, not the prompt.**
   - Split kb-006 into separate hot and cold instant-coffee entries; that would fix #14.
   - Confirm the support-policy assumptions in kb-016, kb-018 and kb-019 with the team.
4. **Cache answers to common questions.** Most customer questions repeat ("how long does cold
   brew last?"). Caching by embedding similarity would answer them with zero LLM tokens.
5. **Smarter routing.** Replace the regex router with a small embedding-based classifier.
   Words like "wrong" or "still" can currently send harmless questions to the expensive
   model.

**Where Is My Order**

1. **Live tracking:** pull status from the courier APIs (Delhivery, BlueDart and others)
   instead of a static CSV. Store `shipped_at` so the delay flag counts from the real ship
   date.
2. **Message-aware replies:** detect cancel, refund and damage requests in the ticket text,
   and reply in Hinglish when the customer wrote in Hinglish. Today, replies depend only on
   order status.
3. **Close the loop:** send replies from the tool (WhatsApp Business API or email), update
   ticket status, and hand over directly from Brew Buddy's order-status path.
4. **Production basics:** add login (the tool currently has none and only listens on
   localhost), plus automated tests and CI.
