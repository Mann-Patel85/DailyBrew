# measure.py: compare a baseline.py run with a brew_buddy.py run.
#
#   python eval/measure.py                      # latest result file of each
#   python eval/measure.py <baseline.json> <brew_buddy.json>
#   add --judge to also score every answer with an LLM judge (bonus)
#
# Cost formula, per question:
#   cost_usd = input_tokens  x input_price_per_1M  / 1,000,000
#            + output_tokens x output_price_per_1M / 1,000,000
#            (+ query embedding tokens x embedding price, brew_buddy only)
#   cost per 1,000 questions (INR) = avg cost_usd per question x 1,000 x USD_TO_INR
import glob, json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "results")
sys.stdout.reconfigure(encoding="utf-8")    # "₹" would crash a default Windows console
sys.path.insert(0, os.path.dirname(HERE))  # brew_buddy/ for imports

# Paid-tier list prices, USD per 1M tokens (input, output), checked 2026-12-03.
#   Gemini: aistudio.google.com/docs/pricing (Standard tier; output includes thinking tokens)
#   Groq:   console.groq.com/docs/models
PRICES = {
    "openai/gpt-oss-120b":   (0.33, 0.71),
    "openai/gpt-oss-20b":    (0.17, 0.36),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.6-flash":      (0.75, 3.75),   # promo price until 2026-12-31 (1.50 / 7.50 after)
}
EMBED_PRICE = 0.15        # gemini-embedding-001, USD per 1M input tokens
USD_TO_INR = 92.93        # Wise mid-market rate, 2026-12-03

# baseline.py does not record which model answered; it is designed to use the
# big model (gpt-oss-120b) for every question, so it is priced at that model.
BASELINE_MODEL = "openai/gpt-oss-120b"


def latest(prefix):
    files = sorted(glob.glob(os.path.join(RESULTS, f"{prefix}_2*.json")))
    if not files:
        sys.exit(f"no {prefix} result files in {RESULTS}")
    return files[-1]


def cost_usd(r, default_model):
    if r.get("model") is None and r.get("route") == "order_status":
        return 0.0                                   # fixed reply, no LLM call
    p_in, p_out = PRICES[r.get("model") or default_model]
    c = r["input_tokens"] * p_in / 1e6 + r["output_tokens"] * p_out / 1e6
    if r.get("retrieval") == "embedding":
        c += r["embed_tokens"] * EMBED_PRICE / 1e6
    return c


def add_embed_tokens(results):
    """Embedding calls don't report usage, so count the query tokens."""
    from brew_buddy import _gemini_client, EMBED_MODEL
    for r in results:
        if r.get("retrieval") == "embedding":
            try:
                r["embed_tokens"] = _gemini_client().models.count_tokens(
                    model=EMBED_MODEL, contents=r["question"]).total_tokens
            except Exception:
                r["embed_tokens"] = max(1, len(r["question"]) // 4)  # rough estimate


# -------------------------------------------------------------------- LLM judge
JUDGE_PROMPT = """You are grading a customer-support chatbot for Daily Brew coffee.
Question: {q}
What a good answer must contain: {expected}
Chatbot answer: {a}

Mark the answer GOOD only if it contains every REQUIRED element and adds no false
or made-up facts; otherwise BAD. Parts described as "bonus", "may", "optional" or
"ideally" are NOT required. The answer does not need to cite sources or KB ids.
Do not require anything that is not in the description above. Reply with JSON only:
{{"verdict": "GOOD" or "BAD", "reason": "<one short sentence>"}}"""


def load_expected():
    lines = open(os.path.join(HERE, "expected.md"), encoding="utf-8").read().splitlines()
    # drop the leading "1." and the trailing "[kb-xxx]" source tags
    return [re.sub(r"\s*\[kb-[^\]]*\]\s*$", "", re.sub(r"^\d+\.\s*", "", l))
            for l in lines if re.match(r"^\d+\.", l)]


def judge(results, expected):
    from brew_buddy import call_llm
    judges = [("groq", "openai/gpt-oss-120b"), ("gemini", "gemini-3.6-flash")]
    verdicts = []
    for r, exp in zip(results, expected):
        prompt = JUDGE_PROMPT.format(q=r["question"], expected=exp, a=r["answer"])
        for attempt in range(3):
            try:
                text, *_ = call_llm(judges, "You are a strict, fair grader.", prompt)
                v = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
                break
            except Exception as e:
                v = {"verdict": "ERROR", "reason": str(e)[:100]}
                time.sleep(20)                       # free-tier rate limits
        verdicts.append(v)
    return verdicts


# ------------------------------------------------------------------------- main
def summarise(results, default_model):
    errors = [r for r in results if r.get("error")]
    if errors:
        print(f"WARNING: {len(errors)} question(s) failed on every model and are "
              f"left out of the averages: {[r['question'][:40] for r in errors]}")
    results = [r for r in results if not r.get("error")]
    n = len(results)
    avg = lambda k: sum(r[k] for r in results) / n
    return {"in": avg("input_tokens"), "out": avg("output_tokens"),
            "latency": avg("latency_s"),
            "inr_per_1000": sum(cost_usd(r, default_model) for r in results) / n
                            * 1000 * USD_TO_INR}


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    base_f = args[0] if len(args) > 0 else latest("results_baseline")
    mine_f = args[1] if len(args) > 1 else latest("results_brew_buddy")
    base = json.load(open(base_f, encoding="utf-8"))
    mine = json.load(open(mine_f, encoding="utf-8"))
    add_embed_tokens(mine)

    hand = json.load(open(os.path.join(HERE, "hand_scores.json"), encoding="utf-8"))
    def hand_score(key, f):
        h = hand.get(key, {})
        return sum(h["scores"]) if h.get("file") == os.path.basename(f) else None

    rows = [("Baseline", base, BASELINE_MODEL, hand_score("baseline", base_f)),
            ("Mine", mine, None, hand_score("brew_buddy", mine_f))]

    judged = {}
    if "--judge" in sys.argv:
        expected = load_expected()
        for name, res, _, _ in rows:
            judged[name] = judge(res, expected)
        out = os.path.join(RESULTS, time.strftime("judge_%Y%m%d_%H%M%S.json"))
        json.dump({"baseline_file": os.path.basename(base_f),
                   "mine_file": os.path.basename(mine_f), "verdicts": judged},
                  open(out, "x", encoding="utf-8"), indent=2, ensure_ascii=False)
        print("judge verdicts ->", out)

    print(f"\nbaseline: {os.path.basename(base_f)}\nmine:     {os.path.basename(mine_f)}\n")
    print("| Version | Avg input tokens | Avg output tokens | Est. cost per 1,000 "
          "questions (₹) | Avg latency (s) | Good answers (out of 15) |")
    print("|---|---|---|---|---|---|")
    for name, res, model, hs in rows:
        s = summarise(res, model)
        good = f"{hs}/{len(res)} (hand)" if hs is not None else "not hand-scored"
        if name in judged:
            g = sum(v.get("verdict") == "GOOD" for v in judged[name])
            good += f", {g}/{len(res)} (LLM judge)"
        print(f"| {name} | {s['in']:.0f} | {s['out']:.0f} | ₹{s['inr_per_1000']:.2f} "
              f"| {s['latency']:.2f} | {good} |")
    for name, verdicts in judged.items():
        for i, v in enumerate(verdicts, 1):
            if v.get("verdict") != "GOOD":
                print(f"  judge {name} Q{i}: {v.get('verdict')} - {v.get('reason')}")
