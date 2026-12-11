"""Ways to turn a sketch into a spec: the trained model behind a URL, or plain rules."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from kable.baseline import guess
from kable.check import doubts
from kable.prompt import MAX_SKETCH_CHARS, build_prompt
from kable.spec import SpecError, salvage

TIMEOUT_S = 180      # a sleeping server may need a minute or two to wake
MAX_TOKENS = 1500


class EngineError(RuntimeError):
    """Something the person can act on, in plain words."""


def ask(sketch: str, board: str) -> str:
    """The model's raw reply from any OpenAI-style server. Settings come from KABLE_URL, KABLE_MODEL and KABLE_KEY."""
    base = os.environ.get("KABLE_URL", "").rstrip("/")
    if not base:
        raise EngineError("No model is set up. Set KABLE_URL to the model's address, or use --engine rules.")
    if urlsplit(base).scheme != "https" and urlsplit(base).hostname not in ("localhost", "127.0.0.1"):
        raise EngineError("KABLE_URL must start with https://")
    if len(sketch) > MAX_SKETCH_CHARS:
        raise EngineError(f"This sketch is too long ({len(sketch):,} characters; the limit is {MAX_SKETCH_CHARS:,}).")
    body = {"model": os.environ.get("KABLE_MODEL", "kable"), "temperature": 0, "max_tokens": MAX_TOKENS,
            "messages": [{"role": "user", "content": build_prompt(sketch, board)}],
            "chat_template_kwargs": {"enable_thinking": False}}
    headers = {"Content-Type": "application/json"}
    if os.environ.get("KABLE_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["KABLE_KEY"]
    request = urllib.request.Request(f"{base}/v1/chat/completions", json.dumps(body).encode(), headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:    # noqa: S310 - scheme checked above
            return json.load(response)["choices"][0]["message"]["content"] or ""
    except urllib.error.HTTPError as error:
        raise EngineError(f"The model server answered with error {error.code}.") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise EngineError("Couldn't reach the model server.") from error
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
        raise EngineError("The model server sent something unexpected.") from error


FALLBACK_NOTE = "The model's answer didn't match the code, so this uses the plain rules instead."


def with_fallback(sketch: str, board: str, answer: dict | None, notes: list[str]) -> tuple[dict, list[str]]:
    """The model's answer, unless it disagrees with the code and the rules' answer doesn't."""
    rules = guess(sketch, board)
    if answer is None or (doubts(answer, sketch) and not doubts(rules, sketch)):
        return rules, [FALLBACK_NOTE]
    return answer, notes


def read_sketch(sketch: str, board: str, engine: str) -> tuple[dict, list[str]]:
    """The answer, and notes on any parts of the model's reply that had to be left out or not drawn."""
    if engine == "rules":
        return guess(sketch, board), []
    try:
        spec, notes = salvage(ask(sketch, board))
    except SpecError as error:
        raise EngineError(f"The model's answer wasn't usable ({error}).") from error
    if spec["board"] != board:
        raise EngineError("The model answered for a different board.")
    return with_fallback(sketch, board, spec, notes)
