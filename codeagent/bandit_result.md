# Bandit Security Scan — Severity Breakdown

**Tool:** Bandit 1.9.4 | **Scope:** `codeagent/src/codeagent` (sandbox/.venv/__pycache__ excluded) | **Raw data:** [`bandit_result.csv`](bandit_result.csv)

## Severity breakdown

| Severity | Count |
|----------|------:|
| High     | 0 |
| Medium   | 0 |
| Low      | 53 |
| **Total** | **53** |

No Medium or High severity findings. All 53 findings are Low severity.

## Where the 53 Lows are

| Rule | What it flags | Count | Location |
|------|----------------|------:|----------|
| `B101` assert_used | `assert` statements | 29 | `backend/tests/test_auth.py` (5), `backend/tests/test_sessions.py` (24) — test assertions only |
| `B106` hardcoded_password_funcarg | Mock token strings passed to test calls | 3 | `backend/tests/test_auth.py`: lines 37, 52, 68 |
| `B404` blacklist (import subprocess) | The `subprocess` import itself | 1 | `tools/sandbox_tools.py`: line 7 |
| `B603` subprocess_without_shell_equals_true | `subprocess.run([...])` calls | 10 | `tools/sandbox_tools.py`: lines 51, 52, 53, 54, 55, 56, 59, 60, 157, 195 |
| `B607` start_process_with_partial_path | Same 10 calls, `"uv"` not an absolute path | 10 | `tools/sandbox_tools.py`: lines 51, 52, 53, 54, 55, 56, 59, 60, 157, 195 |

`B603`/`B607` fire twice on the same 10 lines (two rules, one call site each), so the 53 rows resolve to **16 distinct locations**: 24 assert lines in `test_sessions.py`, 5 in `test_auth.py`, 3 mock-token lines in `test_auth.py`, and 11 lines in `sandbox_tools.py` (the import + 10 `subprocess.run` calls).

## By file

| File | Low findings |
|------|-------------:|
| `backend/tests/test_sessions.py` | 24 |
| `tools/sandbox_tools.py` | 21 |
| `backend/tests/test_auth.py` | 8 |

## Assessment

- **B101 (29)** — all in test files; `assert` is the correct, expected way to write pytest assertions. Not a risk.
- **B106 (3)** — fake token strings (`'bad-token'`, `'fake-id-token'`, `'orphan-token'`) used to test auth failure paths, not real credentials.
- **B404 / B603 / B607 (21)** — `tools/sandbox_tools.py` drives `uv add`/`uv run` for the agents' sandbox using `subprocess.run([...])` (list form, `shell=False`), so there's no shell-injection vector; the partial-path warning is expected for a locally installed dev tool.

Two Medium-*confidence* `B105: hardcoded_password_string` false positives (a literal OAuth2 `"bearer"` value in `backend/routers/auth.py`, and a word-list fragment in `frontend/terminal.py`'s secret-redaction regex) were suppressed with documented `# nosec B105` comments prior to this scan — see those files for the inline explanation.

## Reproduce

```bash
cd codeagent
uv run bandit -r src/codeagent -x "**/sandbox/**,**/.venv/**,**/__pycache__/**" -f csv -o bandit_result.csv
```
