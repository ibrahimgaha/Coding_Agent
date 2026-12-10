from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Review:
    goals: list[dict[str, Any]]
    issues: list[dict[str, Any]]
    suggestions: list[str]
    explanation: str

    @classmethod
    def from_dict(cls, data: dict[str, Any], goals: list[str]) -> "Review":
        checked = data.get("goals", [])
        normalized = []
        for i, goal in enumerate(goals):
            if isinstance(checked, dict):
                item = checked.get(f"goal_{i + 1}", {})
            else:
                item = checked[i] if i < len(checked) else {}
            normalized.append({"goal": goal, "satisfied": bool(item.get("satisfied", False)),
                               "evidence": str(item.get("evidence", "No evidence supplied"))})
        issues = data.get("issues", [])
        return cls(normalized, [dict(x) for x in issues if isinstance(x, dict)],
                   [str(x) for x in data.get("suggestions", [])],
                   str(data.get("explanation", "Reviewer returned no explanation.")))

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TestResults:
    syntax_ok: bool
    execution_ok: bool
    execution_available: bool
    output: str = ""
    error: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    requests: int = 0
    cost_usd: float | None = None

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.requests += other.requests
        if self.cost_usd is not None and other.cost_usd is not None:
            self.cost_usd += other.cost_usd
        else:
            self.cost_usd = None


@dataclass
class Iteration:
    number: int
    code: str
    review: dict[str, Any]
    tests: dict[str, Any]
    verdict: str
    duration_seconds: float
    usage: dict[str, Any]
    feedback: str


@dataclass
class Task:
    task_id: str
    use_case: str
    goals: list[str]
    model: str
    review_model: str
    status: str = "running"
    verdict: str = "FALSE"
    iterations: list[Iteration] = field(default_factory=list)
    started_at: str = ""
    ended_at: str = ""
    cost_usd: float | None = 0.0
    total_duration: float = 0.0
    final_path: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    factual_claims: dict[str, int] = field(default_factory=dict)
