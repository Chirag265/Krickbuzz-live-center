import os
import httpx
from dotenv import load_dotenv

load_dotenv(override=True)

groq_key = os.getenv("GROQ_API_KEY", "").strip()
grok_key = os.getenv("GROK_API_KEY", "").strip()
model = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b").strip()

print(
    "GROQ_API_KEY present:", bool(groq_key),
    "| prefix:", groq_key[:4] if groq_key else "MISSING",
    "| len:", len(groq_key),
)
print("GROK_API_KEY present:", bool(grok_key))
print("GROQ_MODEL:", model)

if groq_key and groq_key != "your-groq-api-key":
    r = httpx.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {groq_key}"},
        json={
            "model": model,
            "messages": [{"role": "user", "content": "Say ONLY: GROQ_OK"}],
            "max_tokens": 10,
        },
        timeout=10.0,
    )
    print("HTTP status:", r.status_code)
    print("Response:", r.text[:300])