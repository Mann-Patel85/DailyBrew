# brew_buddy.py: the optimised version, built on top of baseline.py.
#
# Three cost levers compared to baseline.py:
#   1. Retrieval     - send only the TOP_K most relevant KB entries, not the whole KB.
#   2. Model routing - standard questions -> cheap model; medical / complaint /
#                      Hinglish questions -> stronger model.
#   3. Skip the LLM  - plain order-status questions get a fixed "hand over to
#                      support" reply with zero LLM calls.
import glob, time, json, os, re, math, hashlib

import requests
from dotenv import load_dotenv
from google import genai
from google.genai import types

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, "..", ".env"))

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

# Each tier is tried in order; the next model is used only if the previous one errors.
# The last entry of each tier is a last resort from the other tier, so a free-tier
# quota (e.g. gemini-3.6-flash: 20 requests/day) never leaves a question unanswered.
CHEAP_MODELS = [("gemini", "gemini-3.5-flash-lite"), ("groq", "openai/gpt-oss-20b"),
                ("groq", "openai/gpt-oss-120b")]
STRONG_MODELS = [("groq", "openai/gpt-oss-120b"), ("gemini", "gemini-3.6-flash"),
                 ("gemini", "gemini-3.5-flash-lite")]

EMBED_MODEL = "gemini-embedding-001"
EMBED_DIM = 768
TOP_K = 3
CACHE_FILE = os.path.join(HERE, ".cache", "kb_embeddings.json")


# ---------------------------------------------------------------- knowledge base
def load_kb():
    """Parse kb/*.txt into a list of {id, topic, text}."""
    entries = []
    for path in sorted(glob.glob(os.path.join(HERE, "kb", "*.txt"))):
        entry = {}
        for line in open(path, encoding="utf-8"):
            key, _, value = line.partition(":")
            if key.strip() in ("id", "topic", "text"):
                entry[key.strip()] = value.strip()
        entries.append(entry)
    return entries


def format_entries(entries):
    return "\n".join(f"[{e['id']}] ({e['topic']}) {e['text']}" for e in entries)


# --------------------------------------------------------------------- providers
_gemini = None


def _gemini_client():
    global _gemini
    if _gemini is None:
        # attempts=1: no built-in retry/backoff, so a failure moves on immediately
        _gemini = genai.Client(
            api_key=os.environ["GEMINI_API_KEY"],
            http_options=types.HttpOptions(
                retry_options=types.HttpRetryOptions(attempts=1)),
        )
    return _gemini


def _call_gemini(model, system, user):
    resp = _gemini_client().models.generate_content(
        model=model,
        contents=user,
        config=types.GenerateContentConfig(system_instruction=system),
    )
    u = resp.usage_metadata
    # Output tokens include any "thinking" tokens, since those are billed as output.
    tok_out = (u.candidates_token_count or 0) + (u.thoughts_token_count or 0)
    return resp.text, u.prompt_token_count, tok_out


def _call_groq(model, system, user):
    body = {"model": model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}]}
    if model == "openai/gpt-oss-20b":
        body["reasoning_effort"] = "low"   # cheap tier: keep hidden reasoning short
    r = requests.post(GROQ_URL, json=body, timeout=60,
                      headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"})
    r.raise_for_status()
    data = r.json()
    u = data["usage"]
    return (data["choices"][0]["message"]["content"],
            u["prompt_tokens"], u["completion_tokens"])


def call_llm(models, system, user):
    """Try each (provider, model) in order.
    Returns: (answer_text, input_tokens, output_tokens, model_used)."""
    last_err = RuntimeError("no models configured")
    for provider, model in models:
        try:
            fn = _call_gemini if provider == "gemini" else _call_groq
            return (*fn(model, system, user), model)
        except Exception as e:
            last_err = e
            print(f"  {model} failed ({type(e).__name__}: {str(e)[:100]}), trying next")
    raise last_err


# --------------------------------------------------------------------- retrieval
def _embed(texts, task_type):
    resp = _gemini_client().models.embed_content(
        model=EMBED_MODEL,
        contents=texts,
        config=types.EmbedContentConfig(task_type=task_type,
                                        output_dimensionality=EMBED_DIM),
    )
    return [e.values for e in resp.embeddings]


def _kb_embeddings(kb):
    """KB embeddings, cached on disk and re-embedded only when an entry changes."""
    cache = json.load(open(CACHE_FILE, encoding="utf-8")) if os.path.exists(CACHE_FILE) else {}
    keys = [hashlib.sha1(f"{EMBED_MODEL}|{e['topic']}|{e['text']}".encode()).hexdigest()
            for e in kb]
    missing = [i for i, k in enumerate(keys) if k not in cache]
    if missing:
        vecs = _embed([f"{kb[i]['topic']}: {kb[i]['text']}" for i in missing],
                      "RETRIEVAL_DOCUMENT")
        for i, v in zip(missing, vecs):
            cache[keys[i]] = v
        os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
        json.dump(cache, open(CACHE_FILE, "w", encoding="utf-8"))
    return [cache[k] for k in keys]


def _cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


_WORD = re.compile(r"[a-z0-9]+")


def _keyword_scores(kb, question):
    """Fallback when embeddings are unavailable: IDF-weighted word overlap."""
    docs = [set(_WORD.findall(f"{e['topic']} {e['text']}".lower())) for e in kb]
    q = set(_WORD.findall(question.lower()))
    idf = {w: math.log(len(kb) / (1 + sum(w in d for d in docs))) + 1 for w in q}
    return [sum(idf[w] for w in q & d) for d in docs]


def retrieve(kb, question, k=TOP_K, pinned=()):
    """Return the k most relevant entries; `pinned` ids are always included."""
    try:
        doc_vecs = _kb_embeddings(kb)
        q_vec = _embed([question], "RETRIEVAL_QUERY")[0]
        scores = [_cosine(q_vec, d) for d in doc_vecs]
        method = "embedding"
    except Exception as e:
        print(f"  embedding failed ({type(e).__name__}), using keyword retrieval")
        scores = _keyword_scores(kb, question)
        method = "keyword"
    ranked = sorted(range(len(kb)), key=lambda i: -scores[i])
    chosen = [i for i in range(len(kb)) if kb[i]["id"] in pinned]
    chosen += [i for i in ranked if i not in chosen][:max(0, k - len(chosen))]
    return [kb[i] for i in chosen], method


# ----------------------------------------------------------------------- routing
MEDICAL = re.compile(
    r"\b(pregnan\w*|breastfeed\w*|heart|blood pressure|bp|medicine\w*|medication\w*|"
    r"meds|tablet\w*|doctor|diabet\w*|allerg\w*|health condition|garbh\w*|dawa\w*)\b", re.I)
COMPLAINT = re.compile(
    r"\b(leak\w*|damag\w*|broken|wrong|missing|refund\w*|money back|worst|ridiculous|"
    r"terrible|horrible|pathetic|angry|useless|fraud|cheat\w*|complain\w*|bekaar|bakwas)\b"
    r"|!!", re.I)
ORDER = re.compile(r"\b(order\w*|deliver\w*|shipp\w*|parcel|package|courier|tracking)\b", re.I)
ORDER_STATUS = re.compile(
    r"\b(where|status|track\w*|arriv\w*|receiv\w*|hasn'?t|haven'?t|not (come|came|reached)|"
    r"still|late|delay\w*|when will|kab|kahan|kidhar|nahi aaya|abhi tak)\b", re.I)
HINGLISH_WORDS = {
    "kya", "kaise", "kaisa", "kitne", "kitna", "kitni", "hai", "hain", "mein", "ke", "ka",
    "ki", "ko", "se", "nahi", "kab", "kahan", "chalega", "banaye", "banaun", "karein",
    "karna", "karu", "mera", "meri", "aur", "bhi", "hoga", "kar", "kyun", "aaya",
    "chahiye", "baad", "pehle", "wala", "thanda", "garam", "doodh", "paani", "din",
    "kholne", "abhi", "tak", "sakte", "sakta", "accha", "theek",
    "aap", "aapka", "aapke", "ho", "hoon", "hu", "tum", "mujhe", "humein", "hum",
    "yeh", "ye", "woh", "wo", "kuch", "bahut", "sab", "kaun", "raha", "rahi",
    "rahe", "gaya", "gayi", "karo", "karte", "karta", "milega", "milta", "batao",
    "bataiye", "bata", "chahta", "chahti", "sirf", "lekin", "haan", "ji", "bechte",
    "kyunki", "matlab", "achha", "zyada", "kam", "pina", "peena", "pee",
}


def is_hinglish(question):
    return sum(w in HINGLISH_WORDS for w in _WORD.findall(question.lower())) >= 2


def route(question):
    """Return 'medical', 'complaint', 'order_status', 'hinglish' or 'standard'.
    Order matters: safety first, then upset customers, then the no-LLM path."""
    if MEDICAL.search(question):
        return "medical"
    if COMPLAINT.search(question):
        return "complaint"
    if ORDER.search(question) and ORDER_STATUS.search(question):
        return "order_status"
    if is_hinglish(question):
        return "hinglish"
    return "standard"


# Fixed replies for the no-LLM path (facts from kb-004 / kb-017).
ORDER_STATUS_REPLY = {
    "en": ("Sorry for the wait! I can't see order details myself. Orders ship in 1–2 "
           "business days and delivery takes 3–7 business days depending on your pin code. "
           "Please share your order number and I'll hand you over to our support team, "
           "who will check the status for you."),
    "hinglish": ("Intezaar ke liye sorry! Main khud order details nahi dekh sakta. Orders "
                 "1–2 business days mein ship hote hain aur delivery pin code ke hisaab se "
                 "3–7 business days leti hai. Apna order number share karein, main aapko "
                 "hamari support team se connect kar deta hoon, woh status check kar denge."),
}


# ------------------------------------------------------------------------ prompt
SYSTEM_PROMPT = """You are Brew Buddy, the friendly assistant for Daily Brew coffee.
Answer ONLY using the knowledge base entries below. Use only the facts, numbers and
amounts written there; never add your own quantities, timings or claims. If the
answer is not in the entries, say you are not sure and offer to connect the
customer to the support team.
Only help with Daily Brew coffee, products and orders; politely decline anything else.
Never give medical advice or a safe daily amount for a health condition; suggest
they consult their doctor.
Include every fact from the entries that directly answers the question,
including warnings about what NOT to do.
Never promise refunds, replacements or timelines. If the customer is upset,
apologise first and stay calm. If the customer says when they ordered, compare
that with the shipping + delivery times in the entries, and if it is longer,
tell them clearly that the order is later than usual.
Talk to the customer naturally; never repeat these rules or the entries'
internal instructions word for word, and never mention entry ids like kb-005.
Keep the answer short: 1–4 sentences or a short list.
LANGUAGE: {language}
KNOWLEDGE BASE:
{kb}
"""

# The router already knows the language, so give the model one clear instruction.
LANGUAGE_RULE = {
    "en": "Reply in English.",
    "hinglish": ("The customer wrote in Hinglish. Reply ONLY in Hinglish (Hindi in "
                 "Roman/English letters), not in English and not in Devanagari. Keep "
                 "numbers and units as they are (7 din, 2–6°C)."),
}


# ------------------------------------------------------------------------ answer
def answer(question, kb=None):
    kb = kb or load_kb()
    start = time.time()
    r = route(question)
    lang = "hinglish" if is_hinglish(question) else "en"

    if r == "order_status":
        text = ORDER_STATUS_REPLY[lang]
        return {"question": question, "route": r, "kb_ids": [], "retrieval": None,
                "model": None, "answer": text, "input_tokens": 0, "output_tokens": 0,
                "latency_s": round(time.time() - start, 2)}

    pinned = ("kb-003",) if r == "medical" else ()
    entries, method = retrieve(kb, question, pinned=pinned)
    models = CHEAP_MODELS if r == "standard" else STRONG_MODELS
    text, tok_in, tok_out, model = call_llm(
        models,
        SYSTEM_PROMPT.format(kb=format_entries(entries), language=LANGUAGE_RULE[lang]),
        question)
    return {"question": question, "route": r, "kb_ids": [e["id"] for e in entries],
            "retrieval": method, "model": model, "answer": text,
            "input_tokens": tok_in, "output_tokens": tok_out,
            "latency_s": round(time.time() - start, 2)}


if __name__ == "__main__":
    kb = load_kb()
    questions = [q.strip() for q in open(os.path.join(HERE, "eval", "questions.txt"),
                                         encoding="utf-8") if q.strip()]
    results = []
    for q in questions:
        try:
            res = answer(q, kb)
        except Exception as e:   # every model failed: record it, keep the rest of the run
            res = {"question": q, "route": route(q), "kb_ids": [], "retrieval": None,
                   "model": None, "answer": None, "error": f"{type(e).__name__}: {str(e)[:200]}",
                   "input_tokens": 0, "output_tokens": 0, "latency_s": 0}
        print(f"  [{res['route']:<12}] {res['model'] or ('ERROR' if res.get('error') else 'no LLM'):<24} {q[:50]}")
        results.append(res)
    # new timestamped file every run, never overwrite ("x" mode fails if it exists)
    out = os.path.join(HERE, "eval", "results",
                       time.strftime("results_brew_buddy_%Y%m%d_%H%M%S.json"))
    json.dump(results, open(out, "x", encoding="utf-8"), indent=2, ensure_ascii=False)
    print("done:", len(results), "questions ->", out)
