# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

Sage-Code is a coding agent focused on security — the goal is to generate software with security built in from the design stage. The implementation lives in `codeagent/`, a [crewAI](https://crewai.com) multi-agent project (crew type, not a flow).

## Setup and commands

All commands below are run from `codeagent/` (the crewAI project root), not the repo root.

```bash
# Install dependencies (uses uv)
crewai install

# Run the crew (prompts interactively for requirements, see main.py)
crewai run
# or, equivalently, since pyproject.toml defines these as script entry points:
run_crew

# Train / replay / test
train <n_iterations> <filename>
replay <task_id>
test <n_iterations> <eval_llm>

# Run with a trigger payload (JSON string arg)
run_with_trigger '<json_payload>'
```

Python version: `>=3.10,<3.14`. Dependency management is via `uv`; `crewai[tools]==1.14.4` is the pinned dependency in `codeagent/pyproject.toml`.

No test suite, linter, or formatter is currently configured in this repo (`codeagent/tests/` exists but is empty).

Required environment variables live in `codeagent/.env` (not committed). `main.py` calls Gemini directly (`ChatGoogleGenerativeAI`) to generate a topic header, and agents are configured with `llm: gemini/gemini-3.5-flash` in `agents.yaml`, so a Google/Gemini API key is required in addition to any key crewAI itself needs.

## Architecture

### Crew structure (`codeagent/src/codeagent/`)

- `crew.py` — defines the `Codeagent` crew (`@CrewBase`) with 4 agents and 4 tasks run sequentially (`Process.sequential`):
  - `engineering_lead` — designs the system and assigns work; has an MCP tool (`https://mcp.context7.com/mcp`), no sandbox tools.
  - `full_stack_engineer`, `test_engineer`, `security_engineer` — all use `sandbox_tools` to read/write/run code in a shared sandbox directory.
  - Tasks run in order: `design_task` → `code_task` → `test_task` → `security_task`, each feeding context to the next (see `context:` in `tasks.yaml`).
- `config/agents.yaml` / `config/tasks.yaml` — YAML-first definitions of agent roles/goals/backstories and task descriptions/expected outputs. Edit these rather than hardcoding prompt text in Python. Note: agent/task Python method names must match these YAML keys.
- `tools/sandbox_tools.py` — the custom tool set shared by the engineer agents. All sandboxed work happens in a single flat directory (`SANDBOX_DIR`, resolved as `<codeagent>/sandbox/`, auto-created) — the crew is explicitly instructed that "all files are in the same directory; no subdirectories/packages." Tools: `list_sandbox_files`, `read_sandbox_file`, `write_sandbox_file`, `run_sandbox_python` (executes via `uv run` inside the sandbox's own uv project), plus `reset_sandbox()` to wipe and reinitialize the sandbox as a fresh `uv` project with fastapi/sqlite3/bcrypt/oauth2/sqlalchemy/python-jose. Tool caching is explicitly disabled for all sandbox tools since sandbox state changes between calls.
- `tools/custom_tool.py` — unmodified crewAI scaffold template for a `BaseTool` example; not wired into the crew.
- `main.py` — entry point. Prompts the user for free-text requirements, derives a `topic` via a direct Gemini call (`get_topic_header`), then kicks off the crew with `{requirements, topic}` as inputs (note: `code_task`/`test_task`/`security_task` templates reference `{requirements}`; ensure inputs stay in sync with `tasks.yaml` placeholders when editing either).
- `knowledge/user_preference.txt` — static knowledge source content (currently unused placeholder data from the crewAI template, not wired into any agent's `knowledge_sources`).

### The product being built by the crew

The crew's current task is not this repo itself but generating a separate example application: a text-based library system (search/checkout/return books) with a Python/FastAPI backend, JWT auth via OAuth2, bcrypt password hashing, SQLite storage, and SQLAlchemy (chosen specifically to prevent SQL injection). That output is written entirely into `codeagent/sandbox/` by the agents at runtime — it is not hand-written source in this repo.

### `codeagent/AGENTS.md`

Auto-generated crewAI reference doc kept in the project for AI coding assistants. It documents the current crewAI API (agents, tasks, flows, tools, memory, knowledge, deployment) and stresses **verifying the installed crewAI version and consulting live docs (`docs.crewai.com`) before writing crewAI code**, since the framework changes quickly and training data may be stale. Treat it as the authoritative quick-reference for crewAI patterns in this codebase; if it conflicts with live docs, live docs win.

## Known inconsistencies to be aware of

- `crew.py` assigns `full_stack_engineer` and `test_engineer` using `self.agents_config['backend_engineer']` / `['test_engineer']`, but `agents.yaml` defines `full_stack_engineer` (not `backend_engineer`) and has `security_engineer` nested as a child key under `test_engineer` due to indentation — not a top-level key. `security_engineer` in `crew.py` also loads the `test_engineer` config, not a distinct one. These YAML/Python key mismatches will cause `KeyError`s at runtime; check `agents.yaml` structure before assuming an agent config key exists.
- `security_task` in `tasks.yaml` sets `output_file` to a comma-separated string of two paths, which crewAI treats as a single filename, not two files.
- `.gitignore` excludes `.env`, `venv/`, `__pycache__/`, and `*.pyc`. The repo previously had `venv/` committed accidentally (from local crewai installation) — do not re-add virtual environments to git.
