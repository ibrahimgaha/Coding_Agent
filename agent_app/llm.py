from __future__ import annotations

import json
import os
import re
import time
from typing import Any

from .models import Review, Usage


def build_prompt(use_case: str, goals: list[str], last_code: str | None,
                 feedback: str, existing_code: str = "", additional_feedback: str = "") -> str:
    goal_text = "\n".join(f"{i}. {g}" for i, g in enumerate(goals, 1))
    source = last_code or existing_code or "(No prior code. Start from scratch.)"
    return f"""Write or revise a Python program for this use case:\n{use_case}

Mandatory goals (satisfy every one):\n{goal_text}

Previous code:\n```python\n{source}\n```

Independent review feedback and remaining issues:\n{feedback or '(First iteration: no review yet.)'}

User constraints:\n{additional_feedback or '(None)'}

Return only complete Python source code. Preserve working behavior, make focused fixes,
and address every critical/high issue. Do not claim tests were run unless they were.
"""


def _client(kind: str) -> OpenAI:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("Install dependencies from requirements.txt before using the LLM provider.") from exc
    key = os.getenv(f"{kind}_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("Set OPENAI_API_KEY in the environment before starting a task.")
    base_url = os.getenv(f"{kind}_BASE_URL") or os.getenv("OPENAI_BASE_URL")
    return OpenAI(api_key=key, **({"base_url": base_url} if base_url else {}))


def _usage(response: Any, kind: str) -> Usage:
    u = response.usage
    inp = getattr(u, "prompt_tokens", 0) or 0
    out = getattr(u, "completion_tokens", 0) or 0
    rate_in = os.getenv(f"{kind}_INPUT_COST_PER_1M") or os.getenv("INPUT_COST_PER_1M")
    rate_out = os.getenv(f"{kind}_OUTPUT_COST_PER_1M") or os.getenv("OUTPUT_COST_PER_1M")
    cost = ((inp * float(rate_in) + out * float(rate_out)) / 1_000_000
            if rate_in and rate_out else None)
    return Usage(inp, out, 1, cost)


def _call_with_rate_limit_retry(call, max_attempts: int = 4):
    """Retry transient HTTP 429 responses using provider retry hints when present."""
    for attempt in range(max_attempts):
        try:
            return call()
        except Exception as exc:
            if getattr(exc, "status_code", None) != 429 or attempt == max_attempts - 1:
                raise
            wait = None
            response = getattr(exc, "response", None)
            headers = getattr(response, "headers", {}) or {}
            retry_after = headers.get("retry-after") or headers.get("x-ratelimit-reset-tokens")
            if retry_after:
                try:
                    wait = float(retry_after)
                except (TypeError, ValueError):
                    wait = None
            if wait is None:
                match = re.search(r"try again in\s+(\d+(?:\.\d+)?)\s*s", str(exc), re.I)
                if match:
                    wait = float(match.group(1))
            # Short bounded backoff when the provider omits a usable retry hint.
            if wait is None:
                wait = min(2 ** attempt, 8)
            time.sleep(max(0.25, min(wait + 0.15, 60)))


def generate_code(prompt: str, model: str | None = None) -> tuple[str, Usage]:
    client = _client("GENERATION")
    response = _call_with_rate_limit_retry(lambda: client.chat.completions.create(
        model=model or os.getenv("GENERATION_MODEL", "gpt-4.1-mini"),
        messages=[{"role": "system", "content": "You generate correct, safe, maintainable Python. Return source only."},
                  {"role": "user", "content": prompt}], temperature=0.2))
    text = response.choices[0].message.content or ""
    text = re.sub(r"^```(?:python)?\s*|\s*```$", "", text.strip(), flags=re.I)
    if not text.strip():
        raise RuntimeError("The generation model returned empty code.")
    return text.rstrip() + "\n", _usage(response, "GENERATION")


def get_code_feedback(code: str, goals: list[str], use_case: str,
                      model: str | None = None) -> tuple[Review, Usage]:
    goal_fields = {f"goal_{i}": {"type": "object", "properties": {
        "satisfied": {"type": "boolean"}, "evidence": {"type": "string"}},
        "required": ["satisfied", "evidence"], "additionalProperties": False}
        for i in range(1, len(goals) + 1)}
    schema = {"type": "object", "properties": {
        "goals": {"type": "object", "properties": goal_fields,
                  "required": list(goal_fields), "additionalProperties": False},
        "issues": {"type": "array", "items": {"type": "object", "properties": {
            "severity": {"type": "string", "enum": ["critical", "high", "medium", "low"]},
            "issue": {"type": "string"}, "suggestion": {"type": "string"}}, "required": ["severity", "issue", "suggestion"], "additionalProperties": False}},
        "suggestions": {"type": "array", "items": {"type": "string"}},
        "explanation": {"type": "string"}}, "required": ["goals", "issues", "suggestions", "explanation"], "additionalProperties": False}
    client = _client("REVIEW")
    response = _call_with_rate_limit_retry(lambda: client.chat.completions.create(
        model=model or os.getenv("REVIEW_MODEL", "gpt-4.1"), temperature=0,
        response_format={"type": "json_schema", "json_schema": {"name": "code_review", "strict": True, "schema": schema}},
        messages=[{"role": "system", "content": "You are an independent skeptical code reviewer. Never infer success from the author's claims. Check each goal against code evidence; flag missing behavior, bugs, security risks, edge cases, and complexity. Syntax/runtime evidence is supplied separately and must not be invented."},
                  {"role": "user", "content": json.dumps({"use_case": use_case,
                      "goals": [{"id": f"goal_{i}", "requirement": goal} for i, goal in enumerate(goals, 1)],
                      "code": code})}]))
    try:
        data = json.loads(response.choices[0].message.content or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError("Reviewer returned invalid structured JSON.") from exc
    return Review.from_dict(data, goals), _usage(response, "REVIEW")
