"""LLM provider interface. Detection never calls this."""

from typing import Protocol

from pydantic import BaseModel


class LLMClient(Protocol):
    async def complete_json(self, prompt: str, schema: type[BaseModel]) -> BaseModel: ...

    async def complete_text(self, prompt: str) -> str: ...
