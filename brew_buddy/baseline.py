# baseline.py: the naive version. Sends the WHOLE knowledge base every time.
import glob, time, json
import os
import requests
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()  # finds DailyBrew/.env by searching up from this folder


def load_kb():
    text = ""
    for path in sorted(glob.glob("kb/*")):
        text += open(path, encoding="utf-8").read() + "\n"
    return text


SYSTEM_PROMPT = """You are Brew Buddy, the friendly assistant for Daily Brew
coffee.
Answer ONLY using the knowledge base below. If the answer is not in it, say you
are not sure and offer to connect the customer to the support team.
Never give medical advice.
LANGUAGE: Reply in the same language and style the customer uses. If the
customer writes in Hinglish (Hindi words in Roman/English letters, e.g.
"cold brew kitne din chalega?"), reply ONLY in Hinglish in Roman script, not in
English and not in Devanagari. Keep numbers and units as they are (7 din, 2–6°C).
KNOWLEDGE BASE:
{kb}
"""


def call_llm(system, user):
    """Plug in your provider here (Claude, OpenAI, Gemini, Groq...).
    Must return: (answer_text, input_tokens, output_tokens).
    Most provider responses include token usage; use those numbers."""
    # Groq first, Gemini straight after with no delay. Only if BOTH are failing
    # (e.g. both free-tier per-minute limits hit) wait 20 s and try again.
    for attempt in range(3):
        # Primary: Groq openai/gpt-oss-120b
        try:
            r = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
                json={"model": "openai/gpt-oss-120b",
                      "messages": [{"role": "system", "content": system},
                                   {"role": "user", "content": user}]},
                timeout=60,
            )
            r.raise_for_status()
            data = r.json()
            return (data["choices"][0]["message"]["content"],
                    data["usage"]["prompt_tokens"], data["usage"]["completion_tokens"])
        except Exception as e:
            print("  groq failed, using gemini:", str(e)[:100])
        # Secondary: Gemini 3.5 Flash-Lite
        try:
            # attempts=1: no built-in retry/backoff
            client = genai.Client(
                api_key=os.environ["GEMINI_API_KEY"],
                http_options=types.HttpOptions(
                    retry_options=types.HttpRetryOptions(attempts=1)),
            )
            resp = client.models.generate_content(
                model="gemini-3.5-flash-lite",
                contents=user,
                config=types.GenerateContentConfig(system_instruction=system),
            )
            u = resp.usage_metadata
            # thinking tokens are billed as output, so count them
            return (resp.text, u.prompt_token_count,
                    (u.candidates_token_count or 0) + (u.thoughts_token_count or 0))
        except Exception as e:
            if attempt == 2:
                raise
            print("  gemini failed too, waiting 20 s:", str(e)[:100])
            time.sleep(20)


def answer(question):
    kb = load_kb()
    start = time.time()
    text, tok_in, tok_out = call_llm(SYSTEM_PROMPT.format(kb=kb), question)
    return {"question": question, "answer": text,
            "input_tokens": tok_in, "output_tokens": tok_out,
            "latency_s": round(time.time() - start, 2)}


if __name__ == "__main__":
    questions = [q.strip() for q in open("eval/questions.txt", encoding="utf-8")
                 if q.strip()]
    results = [answer(q) for q in questions]
    # new timestamped file every run, never overwrite ("x" mode fails if it exists)
    out = time.strftime("eval/results/results_baseline_%Y%m%d_%H%M%S.json")
    json.dump(results, open(out, "x", encoding="utf-8"), indent=2,
              ensure_ascii=False)
    print("done:", len(results), "questions ->", out)
