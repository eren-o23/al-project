"""The only place that calls a model.

live    call the API and forget the reply
record  reuse a recorded reply if there is one, otherwise call the API and record it
replay  recorded replies only, no network

Replies are keyed by a hash of the whole request, so changing a prompt, model or setting can
never reuse a stale one.
"""

import hashlib
import json
import os
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Self

import anthropic
from pydantic import BaseModel, ValidationError

Request = dict[str, Any]
MODES = ("live", "record", "replay")


class Completion(BaseModel):
    text: str
    stop_reason: str | None
    input_tokens: int
    output_tokens: int
    seconds: float  # of the original call, so a replay reports the real latency


class ReplayMiss(Exception):
    """Replay was asked for something that was never recorded."""


class BudgetExceeded(Exception):
    """The spending limit has been reached."""


class BadReply(Exception):
    """The model refused, was cut off, or did not return usable JSON."""

    def __init__(self, reason: str, completion: Completion) -> None:
        super().__init__(reason)
        self.completion = completion


class LLMClient:
    def __init__(
        self,
        *,
        mode: str,
        cache_dir: Path,
        model: str,
        effort: str = "none",
        base_url: str | None = None,
        api_key: str | None = None,
        price_in: float = 0.0,
        price_out: float = 0.0,
        max_usd: float = float("inf"),
        send: Callable[[Request], Completion] | None = None,
    ) -> None:
        if mode not in MODES:
            raise ValueError(f"PREBIND_LLM_MODE must be one of {MODES}, not {mode!r}")
        self.mode, self.model, self.effort = mode, model, effort
        self.price_in, self.price_out, self.max_usd = price_in, price_out, max_usd
        self.used_keys: set[str] = set()
        self._path = cache_dir / "calls.jsonl"
        self._lock = threading.Lock()
        self._cache: dict[str, Completion] = {}
        if self._path.exists():
            for line in self._path.read_text(encoding="utf-8").splitlines():
                entry = json.loads(line)
                self._cache[entry["key"]] = Completion.model_validate(entry["reply"])
        self.spent_usd = sum(self.cost(c) for c in self._cache.values())
        self._base_url, self._api_key = base_url, api_key
        self._api: anthropic.Anthropic | None = None
        self._send = send or self._call_api

    @classmethod
    def from_env(cls, cache_dir: Path) -> Self:
        env = os.environ
        return cls(
            mode=env.get("PREBIND_LLM_MODE", "replay"),
            cache_dir=cache_dir,
            model=env["PREBIND_MODEL"],
            effort=env.get("PREBIND_EFFORT", "none"),
            base_url=env.get("PREBIND_BASE_URL"),
            api_key=env.get("FIREWORKS_API_KEY") or env.get("ANTHROPIC_API_KEY"),
            price_in=float(env["PREBIND_PRICE_IN"]),
            price_out=float(env["PREBIND_PRICE_OUT"]),
            max_usd=float(env["PREBIND_MAX_USD"]),
        )

    def cost(self, completion: Completion) -> float:
        tokens = completion.input_tokens * self.price_in + completion.output_tokens * self.price_out
        return tokens / 1e6

    def complete(
        self, *, system: str, prompt: str, schema: Request | None = None, max_tokens: int = 8_000
    ) -> Completion:
        request = {
            "model": self.model,
            "effort": self.effort,
            "max_tokens": max_tokens,
            "system": system,
            "prompt": prompt,
            "schema": schema,
        }
        key = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
        with self._lock:
            self.used_keys.add(key)
            if self.mode != "live" and key in self._cache:
                return self._cache[key]
            if self.mode == "replay":
                raise ReplayMiss(f"no recorded reply for request {key[:12]}")
            if self.spent_usd >= self.max_usd:
                raise BudgetExceeded(f"${self.spent_usd:.2f} spent of ${self.max_usd:.2f}")
        completion = self._send(request)
        with self._lock:
            self.spent_usd += self.cost(completion)
            if self.mode == "record":
                self._cache[key] = completion
                self._path.parent.mkdir(parents=True, exist_ok=True)
                with self._path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"key": key, "reply": completion.model_dump()}) + "\n")
        return completion

    def ask[T: BaseModel](
        self, model: type[T], *, system: str, prompt: str, schema: Request | None = None
    ) -> T:
        return self.complete_json(model, system=system, prompt=prompt, schema=schema)[0]

    def complete_json[T: BaseModel](
        self, model: type[T], *, system: str, prompt: str, schema: Request | None = None
    ) -> tuple[T, Completion]:
        """Ask for JSON matching `model`. An unusable reply raises `BadReply`; it is not retried."""
        schema = schema or model.model_json_schema()
        # The provider enforces the schema but does not show it to the model, so state it too.
        system = f"{system}\n\nReply with JSON only, matching this schema:\n{json.dumps(schema)}"
        completion = self.complete(system=system, prompt=prompt, schema=schema)
        if completion.stop_reason != "end_turn":
            raise BadReply(f"stopped because of {completion.stop_reason}", completion)
        text = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", completion.text)
        try:
            return model.model_validate_json(text), completion
        except ValidationError as error:
            raise BadReply(f"reply does not match the schema: {error}", completion) from error

    def _call_api(self, request: Request) -> Completion:
        if self._api is None:
            # The SDK retries rate limits and server errors itself.
            if not self._api_key:
                raise RuntimeError("no API key: add FIREWORKS_API_KEY to .env (see .env.example)")
            self._api = anthropic.Anthropic(
                api_key=self._api_key, base_url=self._base_url, max_retries=6
            )
        options: Request = {}
        if request["effort"] == "none":
            options["thinking"] = {"type": "disabled"}
            if request["schema"]:
                options["output_config"] = {
                    "format": {"type": "json_schema", "schema": request["schema"]}
                }
        else:
            # Enforcing a schema switches reasoning off here, so rely on the prompt instead.
            options["thinking"] = {"type": "adaptive"}
            options["output_config"] = {"effort": request["effort"]}
        started = time.monotonic()
        reply = self._api.messages.create(
            model=request["model"],
            max_tokens=request["max_tokens"],
            system=request["system"],
            messages=[{"role": "user", "content": request["prompt"]}],
            **options,
        )
        return Completion(
            text="".join(block.text for block in reply.content if block.type == "text"),
            stop_reason=reply.stop_reason,
            input_tokens=reply.usage.input_tokens + (reply.usage.cache_read_input_tokens or 0),
            output_tokens=reply.usage.output_tokens,
            seconds=round(time.monotonic() - started, 3),
        )
