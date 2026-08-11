# Sage Code

Sage Code is a security-focused coding agent. You describe an application in plain English inside a terminal chat UI, and a crew of four AI agents — an engineering lead, a full-stack engineer, a test engineer, and a security engineer — designs, builds, tests, and penetration-tests it for you, writing the result to a sandbox directory on disk.

The app itself (the chat UI, auth, and chat history you interact with) is a separate, hand-written FastAPI + Textual application that *hosts* the agent crew. This README covers both: how to run and use the app, the tech stack behind it, and the architecture of the agent crew that does the actual building.

## Contents

- [Quick start](#quick-start)
- [How to use it](#how-to-use-it)
- [Tech stack](#tech-stack)
- [Architecture](#architecture)
- [The agent crew](#the-agent-crew)
- [Project layout](#project-layout)
- [Configuration reference](#configuration-reference)
- [Testing & security scanning](#testing--security-scanning)

## Quick start

All commands run from the `codeagent/` directory (the crewAI project root), using [`uv`](https://docs.astral.sh/uv/) for dependency management — never a manually activated virtualenv, since `uv run` always resolves the correct project environment regardless of what's on your `PATH`.

```bash
cd codeagent
uv sync              # install dependencies into codeagent/.venv
uv run alembic upgrade head   # apply database migrations (first run only)
uv run run_tui        # launch the chat UI
```

`run_tui` starts the Textual terminal app, which in turn boots a local FastAPI auth server on a background thread (`127.0.0.1:8000`) the first time you sign in or sign up.

### Required environment variables

Create `codeagent/.env` with:

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Google Gemini key — powers every agent (`gemini/gemini-3.5-flash`) and the guardrail/topic-header calls |
| `DATABASE_URL` | Postgres connection string (this project uses [Neon](https://neon.tech)) — stores users, chat sessions, and messages |
| `FIREBASE_WEB_API_KEY` | Firebase Web API key — used for the password sign-in REST call |
| `FIREBASE_SERVICE_ACCOUNT_PATH` | Path to a Firebase service-account JSON file (e.g. `./src/codeagent/firebase_creds.json`) — used by the Admin SDK to create/verify/delete users |
| `LANGSMITH_TRACING`, `LANGSMITH_ENDPOINT`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | Optional — LangSmith tracing for the LangChain-based guardrail/topic-header calls |
| `CREWAI_TRACING_ENABLED` | Optional — enables crewAI's own run tracing |

Run database migrations once before first use:

```bash
cd codeagent
uv run alembic upgrade head
```

## How to use it

1. **Sign up / sign in.** On first launch you'll see a sign-up/sign-in card. Signup creates a Firebase Authentication account and a matching row in the Postgres `users` table; sign-in authenticates against Firebase and returns a JWT the TUI uses for every subsequent API call.
2. **Describe what you want built.** Type a request like *"build a text-based library system with checkout/return and JWT auth"* and press Enter. A lightweight guardrail agent first classifies your message:
   - **Greeting / chitchat / off-topic / harmful / prompt-injection** → Sage replies directly and conversationally; no crew runs.
   - **A standalone question** (e.g. "what is SQL injection?") → answered directly by a single LLM call.
   - **A build request** → the full four-agent crew runs, live-narrating its progress (which agent is working, which tool it's using, when each phase finishes).
3. **Find the output.** Once the crew finishes, the generated application lives in `codeagent/sandbox/` — a self-contained `uv` project including `design.md`, the application code, a `README.md` with run instructions, `test_summary.md`, and `security_results.md`.
4. **Chat history.** Press **Ctrl+H** to open history: resume a past chat (its prior turns are replayed as memory for the crew), start a new chat, or delete one.

## Tech stack

**Backend / API**
- [FastAPI](https://fastapi.tiangolo.com/) — REST API for auth and chat-session/message persistence
- [Uvicorn](https://www.uvicorn.org/) — ASGI server, run in-process on a background thread by the TUI
- [SQLAlchemy](https://www.sqlalchemy.org/) (ORM only — no raw SQL anywhere) + [Alembic](https://alembic.sqlalchemy.org/) migrations
- [PostgreSQL](https://www.postgresql.org/) via [Neon](https://neon.tech) — serverless Postgres, stores `users`, `sessions`, `messages`
- [Firebase Authentication](https://firebase.google.com/docs/auth) (Admin SDK + Identity Toolkit REST API) — the sole source of truth for credentials; no password hash is stored in this app's own database

**Frontend**
- [Textual](https://textual.textualize.io/) — full-screen terminal UI framework (Python)
- [httpx](https://www.python-httpx.org/) — the TUI's HTTP client to its own local FastAPI backend

**Agent crew**
- [crewAI](https://crewai.com) — multi-agent orchestration (`Process.sequential`)
- Google **Gemini** (`gemini-3.5-flash`) via `langchain-google-genai` — the LLM behind every agent, the guardrail classifier, and the topic-header/direct-answer calls
- Agents' sandbox tooling drives [`uv`](https://docs.astral.sh/uv/) to spin up a throwaway Python project per build (FastAPI, SQLAlchemy, bcrypt, python-jose, pytest, [Bandit](https://bandit.readthedocs.io/))

## Architecture

Two systems compose this app: the **runtime application** (what you interact with) hosts and drives the **agent crew** (what does the building) on demand.

```mermaid
flowchart TB
    subgraph client["Your terminal"]
        TUI["Textual TUI<br/>(terminal.py)"]
        AuthScreen["Sign-in / Sign-up<br/>(auth_screen.py)"]
        History["Chat history<br/>(history_screen.py)"]
    end

    subgraph localApi["Local FastAPI backend (127.0.0.1:8000, background thread)"]
        AuthRouter["/auth<br/>create_user, token"]
        SessionsRouter["/sessions<br/>create, list, get, delete, messages"]
    end

    subgraph external["External services"]
        Firebase["Firebase Authentication<br/>(Admin SDK + Identity Toolkit)"]
        Neon["Neon Postgres<br/>users / sessions / messages"]
        Gemini["Google Gemini<br/>gemini-3.5-flash"]
    end

    subgraph crewSystem["Agent crew (crewAI, Process.sequential)"]
        Guard["Guardrail classifier<br/>(guardrail.py)"]
        Lead["Engineering Lead"]
        Dev["Full-Stack Engineer"]
        Tester["Test Engineer"]
        Sec["Security Engineer"]
        Sandbox["sandbox/<br/>generated app + reports"]
    end

    TUI --> AuthScreen
    TUI --> History
    AuthScreen -->|"sign up / sign in"| AuthRouter
    History -->|"list / delete / resume"| SessionsRouter
    TUI -->|"save each turn"| SessionsRouter
    AuthRouter --> Firebase
    AuthRouter --> Neon
    SessionsRouter --> Neon

    TUI -->|"user message"| Guard
    Guard -->|"greeting / off-topic / harmful"| TUI
    Guard -->|"standalone question"| Gemini
    Gemini -->|"direct answer"| TUI
    Guard -->|"build request"| Lead

    Lead -->|"design.md"| Dev
    Dev -->|"code + README.md"| Tester
    Dev -.->|"context"| Tester
    Tester -->|"passing tests"| Sec
    Lead -.->|"context"| Sec
    Dev -.->|"context"| Sec

    Lead <-.-> Gemini
    Dev <-.-> Gemini
    Tester <-.-> Gemini
    Sec <-.-> Gemini

    Dev --> Sandbox
    Tester --> Sandbox
    Sec --> Sandbox
    Sandbox -->|"live progress events"| TUI
```

### Runtime request flow

1. **Auth** — `AuthScreen` calls the local FastAPI `/auth` router, which delegates credential creation/verification to Firebase and mirrors a `Users` row (username/email/role, no password) into Neon Postgres via SQLAlchemy.
2. **Chat** — every message you send is screened by the guardrail (a structured-output Gemini call), then routed to a direct answer, a friendly non-answer, or the full build crew. Every turn is persisted to `sessions`/`messages` in Postgres so history is durable across restarts.
3. **Build** — when a build is triggered, `sandbox_tools.py` first wipes and reinitializes `codeagent/sandbox/` as a fresh `uv` project, then the crew runs sequentially, each agent reading/writing files in that sandbox and reporting live progress back to the TUI via crewAI's event bus (`events.py`).

## The agent crew

The crew (`crew.py`, configured in `config/agents.yaml` / `config/tasks.yaml`) runs four agents strictly in sequence — each task's output becomes context for the next:

```mermaid
sequenceDiagram
    participant U as User
    participant L as Engineering Lead
    participant D as Full-Stack Engineer
    participant T as Test Engineer
    participant S as Security Engineer
    participant Sb as sandbox/

    U->>L: requirements
    L->>Sb: design.md (modules, classes, function signatures — no code)
    L->>D: design + assignment
    D->>Sb: application code (SQLAlchemy ORM only, no raw SQL)
    D->>Sb: README.md (run instructions)
    D->>T: code + design context
    T->>Sb: unit + integration tests (pytest)
    T->>T: run pytest, fix failures, re-run until green
    T->>Sb: test_summary.md
    T->>S: passing code + design + code context
    S->>Sb: penetration test file (SQLi, auth bypass, malformed input)
    S->>S: run pentest suite + bandit -r ., fix findings, re-run
    S->>Sb: security_results.md (full bandit output, pass/fail table)
    S->>U: build complete
```

| Agent | Responsibility | Tools |
|---|---|---|
| **Engineering Lead** | Turns your requirements into a design (modules/classes/function signatures, SQLAlchemy models specified, no code written) and assigns work to the other three agents | MCP: [Context7](https://mcp.context7.com/mcp) (library docs lookup) |
| **Full-Stack Engineer** | Implements the design as working code, enforcing SQLAlchemy-only DB access (no string-built SQL), JWT/bcrypt/OAuth2 for auth where relevant; writes the sandbox `README.md` | Sandbox tools |
| **Test Engineer** | Writes and runs pytest unit + integration tests, fixes failures, re-runs until everything passes; must run the real suite and report actual pass/fail output, never assumed results | Sandbox tools |
| **Security Engineer** | Writes penetration tests (real exploit attempts: SQL injection payloads, auth bypass, malformed input) and runs [Bandit](https://bandit.readthedocs.io/); fixes any Medium/High findings and re-scans until clean | Sandbox tools |

All four agents use `gemini/gemini-3.5-flash`. The three engineer agents share the same **sandbox tool set** (`tools/sandbox_tools.py`): `list_sandbox_files`, `read_sandbox_file`, `write_sandbox_file`, `install_sandbox_package`, `run_sandbox_python` — every path is resolved and validated to stay inside `codeagent/sandbox/`, so no tool call (even a maliciously crafted one) can read or write outside it. Each full build starts by wiping the sandbox and reinitializing it as a clean `uv` project pre-seeded with FastAPI, SQLAlchemy, bcrypt, python-jose, pytest, and Bandit.

## Project layout

```
codeagent/
├── src/codeagent/
│   ├── backend/
│   │   ├── main.py              # entry points: run_tui, run_api, run (CLI), train, replay, test
│   │   ├── main_endpoints.py    # FastAPI app (CORS, /healthy, routers)
│   │   ├── crew.py              # @CrewBase: agents, tasks, sequential crew
│   │   ├── guardrail.py         # intent classifier gating the crew
│   │   ├── firebase_auth.py     # Firebase Admin SDK + Identity Toolkit REST wrapper
│   │   ├── database/database.py # SQLAlchemy engine/session (Neon Postgres)
│   │   ├── models/models.py     # Users, Sessions, Messages ORM models
│   │   ├── routers/             # auth.py, sessions.py (FastAPI routers)
│   │   └── tests/                # pytest suite (TestClient + in-memory SQLite)
│   ├── frontend/
│   │   ├── terminal.py          # CodeagentApp: the main Textual chat UI
│   │   ├── auth_screen.py       # sign-in/sign-up screen
│   │   ├── history_screen.py    # chat history modal (resume/delete/new)
│   │   ├── auth_client.py       # httpx client to the local FastAPI backend
│   │   └── events.py            # crewAI event bus -> UI transcript bridge
│   ├── tools/sandbox_tools.py   # sandboxed file/subprocess tools shared by the 3 engineer agents
│   └── config/
│       ├── agents.yaml          # agent roles/goals/backstories
│       └── tasks.yaml           # task descriptions/expected outputs
├── alembic/                     # database migrations
├── sandbox/                     # generated at runtime — the crew's build output (gitignored)
└── pyproject.toml
```

## Configuration reference

Script entry points (defined in `pyproject.toml`, run via `uv run <name>` from `codeagent/`):

| Command | Does |
|---|---|
| `uv run run_tui` | Launch the chat UI (recommended) |
| `uv run crewai run` / `uv run run_crew` | Run the crew once from a blocking CLI prompt (no TUI) |
| `uv run run_api` | Run just the FastAPI backend standalone (no TUI) |
| `uv run train <n> <file>` | Train the crew for `n` iterations |
| `uv run replay <task_id>` | Replay from a specific task |
| `uv run test <n> <eval_llm>` | Run crewAI's built-in evaluation harness |
| `uv run run_with_trigger '<json>'` | Kick off a run with a trigger payload |

## Testing & security scanning

```bash
cd codeagent
uv run pytest                                              # backend test suite
uv run bandit -r src/codeagent -x "**/sandbox/**,**/.venv/**,**/__pycache__/**"   # static security scan
```

See [`bandit_result.md`](codeagent/bandit_result.md) / [`bandit_result.csv`](codeagent/bandit_result.csv) for the current scan results and severity breakdown of this application's own codebase (separate from the security scanning the Security Engineer agent runs against *generated* apps in `sandbox/`).
