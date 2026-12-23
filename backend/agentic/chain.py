"""LLM provider initialization for Vanguard/SAGIR.

Cypher generation and execution are intentionally separated. This module
only returns an LLM; it never grants the model direct database execution.
"""

from backend.config import settings

_llm = None


def get_llm():
    """Initialize the configured LLM provider once."""
    global _llm
    if _llm is not None:
        return _llm

    if settings.llm_provider == "gemini" and settings.gemini_api_key:
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
        except ImportError as exc:
            raise RuntimeError(
                "Gemini was selected but langchain-google-genai is not installed."
            ) from exc
        _llm = ChatGoogleGenerativeAI(
            model="gemini-2.0-flash",
            google_api_key=settings.gemini_api_key,
            temperature=0.1,
            max_output_tokens=2048,
        )
        print("[AI] Using Google Gemini")
        return _llm

    from langchain_ollama import ChatOllama
    _llm = ChatOllama(
        model=settings.ollama_model,
        base_url=settings.ollama_base_url,
        temperature=0.1,
        num_predict=2048,
    )
    print(f"[AI] Using Ollama -- model: {settings.ollama_model}")
    return _llm


def reset_chain():
    """Reset cached LLM instance after a provider/configuration change."""
    global _llm
    _llm = None
