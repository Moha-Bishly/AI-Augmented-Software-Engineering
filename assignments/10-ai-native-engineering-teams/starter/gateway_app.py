"""AI-Native Teams — LLM gateway, task-aware routing, fallback, and cost tracking.

Two LLM tasks of different difficulty, both routed through ONE gateway choke point
(`call_model_with_metrics` / `call_model`) powered by LiteLLM (https://docs.litellm.ai).

Default routing configuration (override via environment variables or local `.env`):
    - EASY_MODEL:     ollama/llama3.1:8b       (local, $0/token, fast for classification)
    - HARD_MODEL:     gemini/gemini-3.5-flash-lite (hosted, stronger reasoning for bug analysis)
    - FALLBACK_MODEL: ollama/llama3.1:8b       (local fallback on cloud error/timeout)

Setup:
    pip install -r requirements.txt
    cp .env.example .env  # set GEMINI_API_KEY (never commit .env!)
Run:
    python gateway_app.py
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import os
from pathlib import Path
import time
from typing import Any

import litellm

# Load a local `.env` file if present (does not overwrite existing OS env vars).
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent / ".env", override=False)
except ImportError:
    pass

# Keep LiteLLM console output clean while preserving explicit errors.
litellm.suppress_debug_info = True

# --- Gateway model configuration (override via environment variables) ----------------
EASY_MODEL = os.getenv("EASY_MODEL", "ollama/llama3.1:8b")
HARD_MODEL = os.getenv("HARD_MODEL", "gemini/gemini-3.5-flash-lite")
FALLBACK_MODEL = os.getenv("FALLBACK_MODEL", "ollama/llama3.1:8b")
OLLAMA_API_BASE = os.getenv("OLLAMA_API_BASE", "http://localhost:11434")
REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "60"))

# Published standard paid-tier pricing (USD per 1,000,000 tokens) used as a fallback
# when LiteLLM's local cost map does not return a price. Local Ollama models are $0.
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gemini/gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini/gemini-3.5-flash": (1.50, 9.00),
    "gemini/gemini-flash-latest": (0.75, 3.75),
    "gemini/gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini/gemini-2.5-flash": (0.30, 2.50),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
}


@dataclass
class CallMetrics:
    """Structured telemetry for a single gateway request."""

    task: str
    requested_model: str
    used_model: str
    fallback_used: bool
    fallback_reason: str | None
    latency_s: float
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cost_usd: float
    output: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def is_local_model(model: str) -> bool:
    """Return True if the model runs locally (e.g., via Ollama) with $0 API cost."""
    return model.startswith(("ollama/", "ollama_chat/"))


def _extract_usage(response: Any) -> tuple[int, int, int]:
    """Extract (prompt_tokens, completion_tokens, total_tokens) from a LiteLLM response."""
    usage = None
    if isinstance(response, dict):
        usage = response.get("usage")
    else:
        usage = getattr(response, "usage", None)

    if usage is None:
        return 0, 0, 0

    def _get(obj: Any, key: str) -> int:
        val = obj.get(key) if isinstance(obj, dict) else getattr(obj, key, 0)
        return int(val or 0)

    prompt_tokens = _get(usage, "prompt_tokens")
    completion_tokens = _get(usage, "completion_tokens")
    total_tokens = _get(usage, "total_tokens") or (prompt_tokens + completion_tokens)
    return prompt_tokens, completion_tokens, total_tokens


def _extract_content(response: Any) -> str:
    """Extract assistant message text from a LiteLLM completion response."""
    choices = response["choices"] if isinstance(response, dict) else response.choices
    first = choices[0]
    message = first["message"] if isinstance(first, dict) else first.message
    content = message["content"] if isinstance(message, dict) else message.content
    return (content or "").strip()


def estimate_cost_usd(
    model: str,
    response: Any,
    prompt_tokens: int,
    completion_tokens: int,
) -> float:
    """Compute request cost in USD (local Ollama = $0; hosted = provider pricing)."""
    if is_local_model(model):
        return 0.0

    try:
        cost = litellm.completion_cost(completion_response=response)
        if cost is not None and cost > 0:
            return float(cost)
    except Exception:  # noqa: BLE001
        pass

    if model in MODEL_PRICING_PER_1M:
        in_per_m, out_per_m = MODEL_PRICING_PER_1M[model]
        return (prompt_tokens * in_per_m + completion_tokens * out_per_m) / 1_000_000.0

    return 0.0


def select_model(task: str) -> str:
    """Map a task difficulty label to its configured model."""
    routing_table = {
        "easy": EASY_MODEL,
        "hard": HARD_MODEL,
    }
    if task not in routing_table:
        supported = ", ".join(sorted(routing_table))
        raise ValueError(f"Unknown task {task!r}. Expected one of: {supported}")
    return routing_table[task]


def call_model_with_metrics(
    model: str,
    prompt: str,
    *,
    task: str = "direct",
    _allow_fallback: bool = True,
    timeout: float | None = None,
) -> CallMetrics:
    """Single choke point for all model calls — invoke, measure, and fall back here.

    Fallback loop guard:
        1. If the primary model is already `FALLBACK_MODEL`, do not fall back again.
        2. When falling back to `FALLBACK_MODEL`, pass `_allow_fallback=False` so a
           secondary failure raises immediately instead of recursing indefinitely.
    """
    effective_timeout = REQUEST_TIMEOUT if timeout is None else timeout
    started = time.perf_counter()

    extra_kwargs: dict[str, Any] = {}
    if is_local_model(model):
        extra_kwargs["api_base"] = OLLAMA_API_BASE

    try:
        resp = litellm.completion(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            timeout=effective_timeout,
            **extra_kwargs,
        )
        latency_s = time.perf_counter() - started
        output = _extract_content(resp)
        prompt_tokens, completion_tokens, total_tokens = _extract_usage(resp)
        cost_usd = estimate_cost_usd(model, resp, prompt_tokens, completion_tokens)
        return CallMetrics(
            task=task,
            requested_model=model,
            used_model=model,
            fallback_used=False,
            fallback_reason=None,
            latency_s=latency_s,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            cost_usd=cost_usd,
            output=output,
        )
    except Exception as exc:  # noqa: BLE001
        if _allow_fallback and model != FALLBACK_MODEL:
            reason = f"{type(exc).__name__}: {exc}"
            print(
                f"[gateway] primary model={model} failed ({reason}); "
                f"falling back to {FALLBACK_MODEL}"
            )
            fallback_metrics = call_model_with_metrics(
                FALLBACK_MODEL,
                prompt,
                task=task,
                _allow_fallback=False,
                timeout=effective_timeout,
            )
            fallback_metrics.requested_model = model
            fallback_metrics.fallback_used = True
            fallback_metrics.fallback_reason = reason
            fallback_metrics.latency_s = time.perf_counter() - started
            return fallback_metrics
        raise


def call_model(
    model: str,
    prompt: str,
    *,
    _allow_fallback: bool = True,
    timeout: float | None = None,
) -> str:
    """Single choke point returning the completion text (with guarded fallback)."""
    return call_model_with_metrics(
        model,
        prompt,
        _allow_fallback=_allow_fallback,
        timeout=timeout,
    ).output


def route_with_metrics(task: str, prompt: str) -> CallMetrics:
    """Route a task to EASY_MODEL or HARD_MODEL and return full call telemetry."""
    model = select_model(task)
    metrics = call_model_with_metrics(model, prompt, task=task)
    fb_tag = " [FALLBACK]" if metrics.fallback_used else ""
    print(
        f"[{task}] requested={metrics.requested_model} used={metrics.used_model}{fb_tag} "
        f"latency={metrics.latency_s:.2f}s tokens={metrics.total_tokens} "
        f"cost=${metrics.cost_usd:.6f}"
    )
    return metrics


def route(task: str, prompt: str) -> str:
    """Pick EASY_MODEL for the easy task and HARD_MODEL for the hard task."""
    return route_with_metrics(task, prompt).output


# --- The two tasks -----------------------------------------------------------------
def classify_sentiment(review: str) -> str:  # EASY
    return route("easy", f"Reply with one word (positive/negative/neutral): {review}")


def explain_bug(code: str) -> str:  # HARD
    return route("hard", f"Explain the bug in this code and suggest a fix:\n{code}")


if __name__ == "__main__":
    print(classify_sentiment("This product totally changed my morning routine!"))
    print(explain_bug("def avg(xs): return sum(xs) / len(xs)  # crashes on []"))
