"""Deterministic client for tests and for running with no API key."""

from pydantic import BaseModel


class FakeLLMClient:
    async def complete_json(self, prompt: str, schema: type[BaseModel]) -> BaseModel:
        if hasattr(schema, "model_validate"):
            return schema.model_validate({"summary": "template", "claims": []})
        raise TypeError("schema must be a pydantic model")

    async def complete_text(self, prompt: str) -> str:
        return "Draft withheld. Use the evidence template."
