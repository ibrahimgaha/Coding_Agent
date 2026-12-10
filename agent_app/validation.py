from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from .models import Review, TestResults


def validate_and_test(code: str, timeout: int = 8) -> TestResults:
    try:
        compile(code, "<generated>", "exec")
    except (SyntaxError, ValueError) as exc:
        return TestResults(False, False, True, error=f"Syntax error: {exc}")
    # Docker provides a separate, network-disabled, read-only container. Fail closed if unavailable.
    try:
        check = subprocess.run(["docker", "info"], capture_output=True, text=True, timeout=4)
        if check.returncode != 0:
            raise RuntimeError(check.stderr.strip() or "Docker daemon unavailable")
        image = "python:3.12-alpine"
        present = subprocess.run(["docker", "image", "inspect", image],
                                 capture_output=True, text=True, timeout=10)
        if present.returncode != 0:
            pulled = subprocess.run(["docker", "pull", image], capture_output=True,
                                    text=True, timeout=180)
            if pulled.returncode != 0:
                raise RuntimeError(pulled.stderr.strip() or "Could not pull sandbox image")
        with tempfile.TemporaryDirectory(prefix="agent-run-") as td:
            root = Path(td)
            (root / "main.py").write_text(code, encoding="utf-8")
            result = subprocess.run([
                "docker", "run", "--rm", "--network", "none", "--read-only",
                "--cap-drop=ALL", "--security-opt", "no-new-privileges",
                "--pids-limit", "64", "--memory", "128m", "--cpus", "0.5",
                "--user", "65534:65534", "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
                "-i", "-v", f"{root}:/work:ro", "-w", "/work", image,
                "python", "-I", "/work/main.py"], input=os.getenv("AGENT_TEST_STDIN", "0\n"),
                capture_output=True, text=True, timeout=timeout)
        return TestResults(True, result.returncode == 0, True, result.stdout[-4000:], result.stderr[-4000:])
    except subprocess.TimeoutExpired as exc:
        # Reaching the container execution limit means the sandbox ran but code did not finish.
        if exc.cmd and "run" in exc.cmd:
            return TestResults(True, False, True, error=f"Generated code exceeded the {timeout}s execution limit")
        return TestResults(True, False, False, error=f"Sandbox setup timed out: {exc}")
    except Exception as exc:
        return TestResults(True, False, False, error=f"Sandbox execution unavailable: {exc}")


def goals_met(review_feedback: Review | dict, test_results: TestResults | dict) -> str:
    review = review_feedback.as_dict() if isinstance(review_feedback, Review) else review_feedback
    tests = test_results.as_dict() if isinstance(test_results, TestResults) else test_results
    goals = review.get("goals", [])
    issues = review.get("issues", [])
    approved = (bool(goals) and all(g.get("satisfied") is True for g in goals)
                and tests.get("syntax_ok") is True
                and tests.get("execution_available") is True
                and tests.get("execution_ok") is True
                and not any(i.get("severity") in ("critical", "high") for i in issues))
    return "TRUE" if approved else "FALSE"
