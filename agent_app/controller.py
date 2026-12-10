from __future__ import annotations

import os
import re
import time
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .llm import build_prompt, generate_code, get_code_feedback
from .models import Iteration, Task, Usage
from .storage import save_task
from .validation import goals_met, validate_and_test


def run_task(use_case: str, goals: list[str], existing_code: str = "",
             additional_feedback: str = "", on_iteration: Callable[[Iteration], None] | None = None) -> Task:
    task = Task(str(uuid.uuid4()), use_case, goals, os.getenv("GENERATION_MODEL", "gpt-4.1-mini"),
                os.getenv("REVIEW_MODEL", "gpt-4.1"), started_at=datetime.now(timezone.utc).isoformat())
    task_dict = asdict(task)
    last_code = None
    feedback = ""
    total_start = time.monotonic()
    for number in range(1, 6):
        start = time.monotonic()
        try:
            prompt = build_prompt(use_case, goals, last_code, feedback, existing_code, additional_feedback)
            code, gen_usage = generate_code(prompt, task.model)
            tests = validate_and_test(code)
            review, review_usage = get_code_feedback(code, goals, use_case, task.review_model)
            usage = Usage()
            usage.cost_usd = 0.0
            usage.add(gen_usage); usage.add(review_usage)
            verdict = goals_met(review, tests)
            feedback = "\n".join([review.explanation] + [f"{i['severity']}: {i['issue']} — {i['suggestion']}" for i in review.issues]
                                  + [f"Unmet goal: {g['goal']} — {g['evidence']}" for g in review.goals if not g['satisfied']]
                                  + ([f"Test error: {tests.error}"] if tests.error else []))
            iteration = Iteration(number, code, review.as_dict(), tests.as_dict(), verdict,
                                  time.monotonic() - start, asdict(usage), feedback)
            task.iterations.append(iteration)
            task.cost_usd = (task.cost_usd + usage.cost_usd
                             if task.cost_usd is not None and usage.cost_usd is not None else None)
            task.verdict = verdict
            if on_iteration:
                on_iteration(iteration)
            if verdict == "TRUE":
                out_dir = Path(os.getenv("APPROVED_OUTPUT_DIR", "approved")).resolve()
                out_dir.mkdir(parents=True, exist_ok=True)
                safe = re.sub(r"[^A-Za-z0-9_-]+", "_", use_case[:40]).strip("_") or "generated"
                path = (out_dir / f"{safe}_{task.task_id[:8]}.py").resolve()
                if path.parent != out_dir:
                    raise RuntimeError("Invalid output path")
                path.write_text(code, encoding="utf-8")
                task.final_path = str(path)
                task.status = "successful"
                break
            last_code = code
        except Exception as exc:
            task.status = "error"
            task.iterations.append(Iteration(number, last_code or "", {}, {}, "FALSE",
                time.monotonic() - start, {}, f"Task stopped: {type(exc).__name__}: {exc}"))
            break
    if task.status == "running":
        task.status = "failed"
    task.ended_at = datetime.now(timezone.utc).isoformat()
    task.total_duration = time.monotonic() - total_start
    save_task(asdict(task))
    return task
