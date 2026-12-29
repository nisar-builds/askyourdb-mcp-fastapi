from askyourdb.config import Settings
from askyourdb.llm.base import LLMError, Provider

PROVIDERS = ("anthropic", "openai")


def make_provider(name: str, settings: Settings) -> Provider:
    """Build a provider from settings. Raises LLMError(not_configured) if it can't be used."""
    if name == "anthropic":
        from askyourdb.llm.anthropic_provider import AnthropicProvider

        return AnthropicProvider(
            api_key=settings.api_key("anthropic"),
            model=settings.anthropic_model,
            hard_model=settings.anthropic_hard_model,
            effort=settings.anthropic_effort,
            hard_effort=settings.anthropic_hard_effort,
            refusal_fallback=settings.anthropic_refusal_fallback,
            max_retries=settings.llm_max_retries,
            timeout=settings.llm_timeout_seconds,
            max_tokens=settings.llm_max_output_tokens,
        )
    if name == "openai":
        from askyourdb.llm.openai_provider import OpenAIProvider

        return OpenAIProvider(
            api_key=settings.api_key("openai"),
            model=settings.openai_model,
            hard_model=settings.openai_hard_model,
            effort=settings.openai_effort,
            hard_effort=settings.openai_hard_effort,
            max_retries=settings.llm_max_retries,
            timeout=settings.llm_timeout_seconds,
            max_tokens=settings.llm_max_output_tokens,
        )
    raise LLMError("not_configured", f"Unknown provider {name!r}. Use one of: {', '.join(PROVIDERS)}.", name)
