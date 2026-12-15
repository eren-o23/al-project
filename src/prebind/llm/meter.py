"""Adds up what one thread costs, including replies that turned out to be unusable."""

from typing import Any

from pydantic import BaseModel

from prebind.llm.client import BadReply, Completion, LLMClient


class Meter:
    def __init__(self, llm: LLMClient) -> None:
        self.llm = llm
        self.calls = self.input_tokens = self.output_tokens = 0
        self.seconds = 0.0

    def ask[T: BaseModel](
        self, model: type[T], *, system: str, prompt: str, schema: dict[str, Any] | None = None
    ) -> T:
        try:
            parsed, completion = self.llm.complete_json(
                model, system=system, prompt=prompt, schema=schema
            )
        except BadReply as error:
            self._add(error.completion)
            raise
        self._add(completion)
        return parsed

    def _add(self, completion: Completion) -> None:
        self.calls += 1
        self.input_tokens += completion.input_tokens
        self.output_tokens += completion.output_tokens
        self.seconds += completion.seconds

    def totals(self) -> dict[str, Any]:
        return {
            "calls": self.calls,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "seconds": round(self.seconds, 3),
        }
