"""One place that knows how to create a chat model for every provider."""

from __future__ import annotations

from typing import Any, Literal

from langchain_core.language_models import BaseChatModel

from niryat_api.settings import LlmProvider, Settings

Job = Literal["write", "plan", "judge"]
TIMEOUT_S = 60

#: Claude Opus 5.5 is the default where Anthropic is called directly. On Bedrock and Databricks the default is
#: Haiku 5.5, because the cloud version of this project optimises for cost (see docs/adr/0007-model-choice.md). The
#: first word of a name on Bedrock says where AWS may calculate: "global" anywhere, "in" only in India (from Mumbai).
DEFAULT_MODELS: dict[LlmProvider, str] = {
    "offline": "offline-rules",
    "ollama": "gemma4:e4b-it-qat",
    "anthropic": "claude-opus-5-5",
    "bedrock": "global.anthropic.claude-haiku-5-5",
    "databricks": "databricks-claude-haiku-5-5",
}

#: Ollama loads a model again when the size of its window changes. One size for every call avoids that.
OLLAMA_WINDOW = 8192
OLLAMA_KEEP_ALIVE = "30m"
#: A laptop without a graphics card needs a while to read a long prompt, but no answer may hang for ever.
OLLAMA_TIMEOUT_S = 180


def model_name(settings: Settings, job: Job = "write") -> str:
    chosen = {"plan": settings.llm_planner_model, "judge": settings.llm_judge_model}.get(job, "")
    return chosen or settings.llm_model or DEFAULT_MODELS[settings.llm_provider]


def _claude_options(name: str, job: Job) -> dict[str, Any]:
    """Claude 5 models think adaptively and reject sampling parameters, so ``effort`` is the only dial. Haiku 4.5 does not
    have it."""
    # A stream that ends without a reason broke off. LangChain checks this by itself only at Anthropic's own address.
    options: dict[str, Any] = {"timeout": TIMEOUT_S, "max_retries": 2, "require_finish_signal": True}
    if "haiku-4" not in name:
        options["output_config"] = {"effort": {"plan": "low", "write": "medium", "judge": "high"}[job]}
    return options


def _fallback(name: str) -> dict[str, Any]:
    """If a safety classifier declines by mistake, the API retries on another model by itself. Haiku and Bedrock do not
    offer this. There the template writer takes over."""
    if "haiku" in name:
        return {}
    return {"betas": ["server-side-fallback-2026-07-01"], "model_kwargs": {"fallbacks": "default"}}


def create_chat_model(settings: Settings, job: Job = "write") -> BaseChatModel | None:
    """The model for a job, or None when the app runs offline on rules alone."""
    name = model_name(settings, job)
    # Adaptive thinking counts as output, so the limit is well above the length of an answer.
    max_tokens = settings.max_answer_tokens * 4
    match settings.llm_provider:
        case "offline":
            return None
        case "ollama":
            from langchain_ollama import ChatOllama

            return ChatOllama(
                model=name,
                base_url=settings.ollama_url,
                # Thinking makes a small model ten times slower, and its facts come from the evidence anyway.
                reasoning=False if job != "judge" else None,
                temperature=0,
                num_ctx=OLLAMA_WINDOW,
                num_predict=settings.max_answer_tokens,
                keep_alive=OLLAMA_KEEP_ALIVE,
                client_kwargs={"timeout": OLLAMA_TIMEOUT_S},
            )
        case "anthropic":
            from langchain_anthropic import ChatAnthropic

            return ChatAnthropic(  # type: ignore[call-arg]
                model=name, max_tokens=max_tokens, **_claude_options(name, job), **_fallback(name)
            )
        case "bedrock":
            from langchain_aws import ChatAnthropicBedrock

            return ChatAnthropicBedrock(  # type: ignore[call-arg]
                model=name,
                region_name=settings.aws_region,
                max_tokens=max_tokens,
                **_claude_options(name, job),
            )
        case "databricks":
            from langchain_anthropic import ChatAnthropic

            from niryat_api.llm.databricks import async_claude, claude

            # The documentation of Databricks does not mention "effort", so the model uses its default.
            return ChatAnthropic(  # type: ignore[call-arg]
                model=name,
                max_tokens=max_tokens,
                client=claude(TIMEOUT_S),
                async_client=async_claude(TIMEOUT_S),
                require_finish_signal=True,
            )
