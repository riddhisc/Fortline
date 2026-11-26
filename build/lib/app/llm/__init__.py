from app.core.config import get_settings
from app.llm.fake import FakeLLMClient
from app.llm.groq import GroqClient


def get_llm():
    provider = get_settings().llm_provider.lower()
    if provider == "groq":
        return GroqClient()
    return FakeLLMClient()
