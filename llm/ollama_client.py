"""The one place that talks to Ollama. Every model call in the program goes through ask_json().

The model and the timeout are set in config/settings.py.
"""

import json
import logging
import re

import ollama

from config.settings import OLLAMA_MODEL, REQUEST_TIMEOUT_SECONDS, WRITING_TEMPERATURE

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)   # no "INFO:httpx:HTTP Request" line per model call

MODEL = OLLAMA_MODEL

# A stuck request raises after REQUEST_TIMEOUT_SECONDS instead of hanging forever;
# find.py records it as a failed job and moves on.
client = ollama.Client(timeout=REQUEST_TIMEOUT_SECONDS)


def extract_json(content: str) -> dict:
    """Pull the JSON object out of a model response (strips <think> blocks)."""
    content = re.sub(r"<think>.*?</think>", "", content or "", flags=re.DOTALL).strip()
    match = (
        re.search(r"```json\s*({.*?})\s*```", content, re.DOTALL)
        or re.search(r"({.*})", content, re.DOTALL)
    )
    if not match:
        raise ValueError("no JSON object found in model response")
    return json.loads(match.group(1))


def ask_json(prompt: str, schema: dict, temperature: float = WRITING_TEMPERATURE) -> dict:
    """Ask the model one thing and get its answer as a dict in the shape of `schema`. Raises when it can't be read."""
    args = dict(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        format=schema,   # forces the output shape
        options={"temperature": temperature},
    )
    try:
        # think=False stops Qwen3-style models from "thinking" first, which is
        # slow and can stall when combined with a JSON schema constraint.
        response = client.chat(think=False, **args)
    except TypeError:   # older ollama package without the think argument
        response = client.chat(**args)
    return extract_json(response.message.content)
