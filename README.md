# Agent Lab

Streamlit application for iterative Python generation, independent code review, evidence based approval, and SQLite history.

## Run

1. Create a virtual environment and install `requirements.txt`.
2. Copy `.env.example` to `.env`, set `OPENAI_API_KEY` (or independent `GENERATION_API_KEY` and `REVIEW_API_KEY`), select generation and review models, and enter per-million-token prices for both roles. `OPENAI_BASE_URL` is a shared endpoint; `GENERATION_BASE_URL` and `REVIEW_BASE_URL` can configure endpoints independently.
3. Install and start Docker. The application executes generated source only in an isolated container with networking disabled, a read-only source mount/root filesystem, dropped capabilities, resource limits, and a timeout. If Docker is unavailable, runtime evidence is unavailable and no code can be approved.
4. Run `streamlit run app.py`.

The generation and reviewer models are configured independently. The reviewer returns strict structured JSON with a separate required field for every goal. A task can be approved only when every requested goal is affirmatively supported by the review, syntax compilation passes, sandbox execution succeeds, and no critical/high severity issue remains. At most five iterations are run. Only approved code is saved under `approved/`; every task and code version is recorded in SQLite. By default, the sandbox sends `0` plus a newline to support simple interactive programs; set `AGENT_TEST_STDIN` to change the smoke-test input.

## Metrics and limits

- Success rate: successful completed tasks / all completed tasks. Source: SQLite task verdicts.
- Cost per task: reported API token cost / completed tasks. Source: model usage and configured rates. Defaults to zero until rates are configured; local CPU and container image download cost are excluded.
- Average latency: persisted wall-clock task durations / completed tasks.
- Tool selection accuracy: N/A; this workflow does not yet label expected versus actual tool choices.
- Factual accuracy and hallucination rate: N/A; generated factual claims are not independently fact checked.

Unavailable metrics are shown as N/A. Syntax and executing a program are useful generic checks, not a substitute for domain-specific tests; include required behavior as explicit goals. The reviewer model is independent of the generator configuration but remains an LLM and can make mistakes, so review evidence and generated output are shown for inspection.

## Configuration

`OPENAI_API_KEY`, `OPENAI_BASE_URL`, `GENERATION_API_KEY`, `GENERATION_BASE_URL`, `REVIEW_API_KEY`, `REVIEW_BASE_URL`, `GENERATION_MODEL`, `REVIEW_MODEL`, `DATABASE_PATH`, `APPROVED_OUTPUT_DIR`, and per-role `*_INPUT_COST_PER_1M` / `*_OUTPUT_COST_PER_1M` rates.
