"""Textual chat-style terminal UI for the codeagent crew.

Replaces the old blocking-input() CLI flow in main.py with an interactive
app: the user types requirements into an Input widget, the crew runs on a
background worker thread, and crewAI's lifecycle events (from events.py)
stream into a scrolling transcript live as agents/tools do their work.
"""

from __future__ import annotations

import logging
import sys
import traceback
from pathlib import Path
from typing import Any

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.reactive import reactive
from textual.theme import Theme
from textual.widgets import Footer, Input, RichLog, Static

# Pins every theme token Textual's built-in widgets (Footer, etc.) draw from to
# black/blue so no default-theme surface color shows through around the edges.
_SAGE_THEME = Theme(
    name="sage-code",
    dark=True,
    background="#000000",
    surface="#000000",
    panel="#000000",
    primary="#5fd7ff",
    secondary="#2f8fe0",
    accent="#5fd7ff",
    foreground="#5fd7ff",
    boost="#000000",
)

from codeagent.frontend.events import UiEvent, install_listener

# Textual takes over the whole terminal while running, so an unhandled
# exception's traceback flashes past (or is only visible after Textual
# restores the terminal and exits) -- easy to lose. Every crash, whether
# caught inside run_crew or not, gets written here so it survives after the
# app closes and can be pasted back for debugging.
LOG_DIR = Path(__file__).parents[3] / "logs"
LOG_PATH = LOG_DIR / "codeagent.log"


def _setup_logging() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=LOG_PATH,
        filemode="a",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    def _log_unhandled(exc_type, exc_value, exc_tb) -> None:
        # Covers crashes Textual's own run loop doesn't route through
        # run_crew's try/except (e.g. during compose/mount/rendering).
        logging.error(
            "Unhandled exception:\n%s",
            "".join(traceback.format_exception(exc_type, exc_value, exc_tb)),
        )
        sys.__excepthook__(exc_type, exc_value, exc_tb)

    sys.excepthook = _log_unhandled


# NOTE: codeagent.tools.sandbox_tools is intentionally NOT imported here --
# it imports `crewai.tools`, which (like codeagent.backend.crew and
# codeagent.frontend.events' crewai.events) pulls in crewai's whole
# dependency tree. See the lazy imports in run_crew and _log_sandbox_summary
# below, which is the whole reason those two crewai-heavy imports are
# deferred at all -- importing them back in here at module level would
# undo that.

# Single accent blue used for the "sage code" wordmark, matching the brand logo.
_WORDMARK_COLOR = "#5fd7ff"
_WORDMARK_LINES = ("SAGE", "CODE")

# Chunky 5-row-tall block-letter glyphs (full-block Unicode cells) so the
# terminal wordmark reads as blocky pixel art, echoing the brand logo's font.
_BLOCK = "█"
_GLYPHS: dict[str, tuple[str, ...]] = {
    "S": ("███", "██ ", "███", " ██", "███"),
    "A": ("███", "█ █", "███", "█ █", "█ █"),
    "G": ("███", "█  ", "█ █", "█ █", "███"),
    "E": ("███", "█  ", "██ ", "█  ", "███"),
    "C": ("███", "█  ", "█  ", "█  ", "███"),
    "O": ("███", "█ █", "█ █", "█ █", "███"),
    "D": ("██ ", "█ █", "█ █", "█ █", "██ "),
    " ": ("  ", "  ", "  ", "  ", "  "),
}
_GLYPH_HEIGHT = 5


def _render_block_word(word: str, scale: int = 2) -> list[str]:
    """Builds a word's pixel-rows by concatenating each letter's glyph rows,
    replacing '█' with the actual block char and spaces with blank cells.

    Each glyph pixel is repeated `scale` times horizontally and each row
    `scale` times vertically, since terminal cells are taller than they are
    wide — doubling width-only would still look squished without this.
    """
    rows = []
    for row_idx in range(_GLYPH_HEIGHT):
        row = "  ".join(_GLYPHS[ch][row_idx] for ch in word)
        wide_row = "".join(ch * scale for ch in row).replace("█", _BLOCK)
        rows.extend([wide_row] * scale)
    return rows

def _norm_role(role: str | None) -> str:
    """Agent `role` strings come from YAML `>` folded scalars, which append a
    trailing newline -- strip it so role strings can be used as dict keys/
    compared reliably (crewAI exposes the raw role via `.agent_role`)."""
    return (role or "").strip()


# Keyed by each agent's normalized `role` string from config/agents.yaml (the
# value crewAI exposes on events as `agent_role`, run through _norm_role), so
# tool/agent lines are color-coded per agent.
AGENT_COLORS = {
    "Engineering Lead for the engineering team, delegating and reviewing the work of the engineers": "cyan",
    "Full Stack Engineer who can write code to achieve the design described by the engineering lead": "green",
    "An engineer with python coding skills who can write unit tests for the given code,": "yellow",
    "An engineer with a focus in security,": "magenta",
}

# Short, natural-language name for each agent, used when narrating what's
# happening instead of printing the full role string from agents.yaml.
AGENT_LABELS = {
    "Engineering Lead for the engineering team, delegating and reviewing the work of the engineers": "The engineering lead",
    "Full Stack Engineer who can write code to achieve the design described by the engineering lead": "The full-stack engineer",
    "An engineer with python coding skills who can write unit tests for the given code,": "The test engineer",
    "An engineer with a focus in security,": "The security engineer",
}

# Which agent owns each task, keyed by the short `name:` field set on each
# task in config/tasks.yaml -- used to label task_started/task_completed
# lines, which crewAI doesn't tag with an agent_role directly.
TASK_AGENT_LABELS = {
    "design_task": "The engineering lead",
    "code_task": "The full-stack engineer",
    "test_task": "The test engineer",
    "security_task": "The security engineer",
}

# Natural-language description of what starting/finishing each task means,
# so the transcript reads like a plain-English narration of the build
# instead of raw "task_started: design_task" log lines.
TASK_STARTED_PHRASES = {
    "design_task": "is designing the system: mapping out the modules, data models, and how the pieces fit together.",
    "code_task": "is implementing the design: writing the FastAPI backend, SQLAlchemy models, and authentication.",
    "test_task": "is writing unit and integration tests, and fixing anything they turn up.",
    "security_task": "is writing penetration tests and running a bandit security scan to look for vulnerabilities.",
}
TASK_DONE_PHRASES = {
    "design_task": "finished the design -- see sandbox/design.md.",
    "code_task": "finished implementing the app.",
    "test_task": "finished testing -- see sandbox/test_summary.md.",
    "security_task": "finished the security review -- see sandbox/security_results.md.",
}

# @tool()-declared names from tools/sandbox_tools.py (capitalization as
# written there, including the inconsistent lowercase "write").
TOOL_LIST = "List Sandbox Files"
TOOL_READ = "Read Sandbox File"
TOOL_WRITE = "write Sandbox File"
TOOL_INSTALL = "Install Sandbox Package"
TOOL_RUN = "Run Sandbox Python File"


def _tool_arg(args: Any, key: str) -> Any:
    """tool_args is the raw kwargs dict passed to the tool call."""
    if isinstance(args, dict):
        return args.get(key)
    return None


def _describe_command(command: str) -> str:
    """Plain-language gloss for a `Run Sandbox Python File` command, so the
    transcript says what running it accomplishes instead of just echoing the
    raw command string back."""
    head = command.strip().split()[0] if command.strip() else ""
    if head == "pytest":
        return f"running the test suite (`{command}`)"
    if head == "bandit":
        return f"running a bandit security scan (`{command}`)"
    if command.endswith(".py"):
        return f"running `{command}` to check it works"
    return f"running `{command}`"


def _describe_tool_started(tool_name: str | None, args: Any) -> str:
    """Natural-language description of a sandbox tool call that just started."""
    filename = _tool_arg(args, "filename")
    command = _tool_arg(args, "command")
    package = _tool_arg(args, "package")
    if tool_name == TOOL_WRITE:
        if filename == "README.md":
            return "is writing README.md with instructions for running the app"
        return f"is writing `{filename}`" if filename else "is writing a file"
    if tool_name == TOOL_READ:
        return f"is reading `{filename}`" if filename else "is reading a file"
    if tool_name == TOOL_LIST:
        return "is checking what's already in the sandbox"
    if tool_name == TOOL_INSTALL:
        return f"is installing the `{package}` package" if package else "is installing a package"
    if tool_name == TOOL_RUN:
        return f"is {_describe_command(command)}" if command else "is running a command"
    return f"is using {tool_name}"


def _describe_tool_finished(tool_name: str | None, args: Any, output: Any) -> str:
    """Natural-language description of a sandbox tool call that just finished."""
    filename = _tool_arg(args, "filename")
    command = _tool_arg(args, "command")
    package = _tool_arg(args, "package")
    if tool_name == TOOL_WRITE:
        if filename == "README.md":
            return "wrote README.md -- instructions for running the app are ready in sandbox/README.md"
        return f"saved `{filename}`" if filename else "saved a file"
    if tool_name == TOOL_READ:
        return f"finished reading `{filename}`" if filename else "finished reading a file"
    if tool_name == TOOL_LIST:
        return "listed the sandbox files"
    if tool_name == TOOL_INSTALL:
        ok = isinstance(output, str) and output.startswith("exit code: 0")
        status = "installed" if ok else "failed to install"
        return f"{status} the `{package}` package" if package else f"{status} a package"
    if tool_name == TOOL_RUN:
        exit_code = None
        if isinstance(output, str) and output.startswith("exit code:"):
            exit_code = output.splitlines()[0].removeprefix("exit code:").strip()
        desc = _describe_command(command) if command else "ran a command"
        if exit_code is not None:
            status = "succeeded" if exit_code == "0" else f"failed (exit code {exit_code})"
            return f"finished {desc} -- {status}"
        return f"finished {desc}"
    return f"finished using {tool_name}"


# Maps UiEvent.kind -> (rich text style, glyph) used as the transcript line prefix.
EVENT_STYLES = {
    "crew_started": ("bold white", "▶"),
    "crew_completed": ("bold green", "✔"),
    "crew_failed": ("bold red", "✘"),
    "task_started": ("bold blue", "▶"),
    "task_completed": ("bold green", "✔"),
    "task_failed": ("bold red", "✘"),
    "agent_started": ("white", "…"),
    "agent_completed": ("white", "✔"),
    "agent_error": ("bold red", "✘"),
    "tool_started": ("dim white", "→"),
    "tool_finished": ("dim white", "←"),
    "tool_error": ("bold red", "✘"),
}


_BANNER_SCALE = 2


class GradientBanner(Static):
    """A large, centered "SAGE" / "CODE" block-letter wordmark, echoing the brand logo."""

    def on_mount(self) -> None:
        self.styles.width = "100%"
        self.styles.content_align = ("center", "middle")
        # Each word is _GLYPH_HEIGHT * scale rows tall, plus one blank row between them.
        word_height = _GLYPH_HEIGHT * _BANNER_SCALE
        self.styles.height = word_height * len(_WORDMARK_LINES) + (len(_WORDMARK_LINES) - 1)

    def render(self) -> Text:
        banner = Text()
        for i, word in enumerate(_WORDMARK_LINES):
            if i:
                banner.append("\n")
            for row in _render_block_word(word, scale=_BANNER_SCALE):
                banner.append(row + "\n", style=f"bold {_WORDMARK_COLOR}")
        banner.justify = "center"
        return banner


class StatusPanel(Static):
    """Single-line header bar showing the crew's current task and active agent.

    `phase`/`active_agent` are Textual reactives: assigning to them from
    _render_event automatically triggers a re-render, no manual refresh needed.
    """

    phase = reactive("Idle")
    active_agent = reactive("-")

    def render(self) -> str:
        return f"[b]Phase:[/b] {self.phase}    [b]Active agent:[/b] {self.active_agent}"


class CodeagentApp(App):
    """Chat-style TUI for driving the codeagent security-focused coding crew."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        # Configured here, not just in this module's main(), because the
        # actual `run_tui` script entry point (codeagent.backend.main:run_tui)
        # constructs CodeagentApp directly without ever calling main() --
        # logging.basicConfig only takes effect on its first call, so it's
        # safe to also call this from main() below without double-configuring.
        _setup_logging()
        super().__init__(*args, **kwargs)

    # Ctrl+Q is intercepted by VS Code's integrated terminal before it reaches
    # the app, so Ctrl+C is bound instead (explicit, since the Input widget
    # can otherwise swallow the default KeyboardInterrupt-on-Ctrl+C behavior
    # while focused).
    BINDINGS = [("ctrl+c", "quit", "Quit")]
    ENABLE_COMMAND_PALETTE = False

    CSS = """
    Screen {
        background: #000000;
        layout: vertical;
    }

    #banner {
        width: 100%;
        /* No fixed/centered alignment here on purpose -- see
           _center_banner_once, which computes and freezes a top margin
           after the first layout pass instead. */
    }

    #banner.hidden {
        display: none;
    }

    #status {
        height: 1;
        padding: 0 1;
        background: #000000;
        color: #5fd7ff;
        border: round #2f8fe0;
        display: none;
    }

    #status.active {
        display: block;
    }

    #chat-body {
        height: 1fr;
        /* No align-vertical here on purpose: centering the whole group
           made the banner re-shift (and slide up against the top edge)
           every time the status bar / transcript toggled visible on first
           submit, since the group's total height changed. Top-anchored
           flow keeps the banner in one fixed spot regardless. */
    }

    #transcript-scroll {
        width: 100%;
        height: 1fr;
        display: none;
    }

    #transcript-scroll.active {
        display: block;
    }

    #transcript {
        height: 1fr;
        border: round #2f8fe0;
        padding: 0 1;
        background: #000000;
    }

    #prompt {
        width: 100%;
        background: #000000;
        border: tall #2f8fe0;
    }

    #prompt:focus {
        border: tall #5fd7ff;
    }
    """

    TITLE = "codeagent"
    SUB_TITLE = "security-focused coding crew"

    def compose(self) -> ComposeResult:
        """Lay out: minimal wordmark + input at first; status bar and transcript
        stay hidden (display: none) until the first request is submitted."""
        with Vertical(id="chat-body"):
            yield GradientBanner(id="banner")
            yield StatusPanel(id="status")
            with VerticalScroll(id="transcript-scroll"):
                yield RichLog(id="transcript", wrap=True, markup=True, highlight=False)
        yield Input(placeholder="What do you want to build today?", id="prompt")
        yield Footer()

    _listener_installed = False

    def on_mount(self) -> None:
        # Registers the brand theme so built-in widget chrome (Footer, etc.)
        # pulls from our black/blue tokens instead of Textual's default palette.
        self.register_theme(_SAGE_THEME)
        self.theme = "sage-code"
        self.query_one("#prompt", Input).focus()

        # install_listener() is NOT called here: it lazily imports crewai.events
        # (see events.py), which pulls in crewai's full dependency tree
        # (~7s). Calling it in on_mount, on the main/UI thread, would block
        # Textual's render loop and delay the app's first frame by that much.
        # It's deferred to run_crew's background thread instead (see below).

        # Deferred to after the first layout pass, since widget .size isn't
        # settled yet inside on_mount itself.
        self.call_after_refresh(self._center_banner_once)

    def _center_banner_once(self) -> None:
        """Vertically centers the banner within the idle screen (just the
        banner is visible at this point -- status/transcript start hidden),
        then leaves its margin alone for good.

        This runs exactly once, not on every layout change. Centering
        #chat-body itself (align-vertical: middle) was tried first, but that
        re-centers the whole banner+status+transcript group every time
        content is added -- which shifted the banner upward, toward the top
        edge, the moment the status bar/transcript became visible on first
        submit. Freezing a fixed top margin here instead means new content
        added below always grows downward from a fixed point, and the
        banner never moves again after this.
        """
        banner = self.query_one("#banner", GradientBanner)
        chat_body = self.query_one("#chat-body")
        offset = max((chat_body.size.height - banner.size.height) // 2, 0)
        banner.styles.margin = (offset, 0, 0, 0)

    def _ensure_listener_installed(self) -> None:
        """Registers on crewAI's global event bus, once, on first submission.

        Must run on the background worker thread (see run_crew) -- it's what
        actually pays crewai's ~7s import cost, so doing it here instead of
        on_mount keeps that cost off the UI thread and off app startup.
        """
        if self._listener_installed:
            return
        install_listener(self._handle_event)
        self._listener_installed = True

    def _log(self, text: str) -> None:
        """Appends one line (Rich markup allowed) to the transcript log."""
        self.query_one("#transcript", RichLog).write(text)

    def _handle_event(self, event: UiEvent) -> None:
        # Called from the crewAI event bus on the background worker thread (see
        # run_crew's thread=True); call_from_thread hands the update back to
        # Textual's own event loop so widget mutation stays thread-safe.
        self.call_from_thread(self._render_event, event)

    def _render_event(self, event: UiEvent) -> None:
        """Writes one UiEvent to the transcript, in natural language, and
        updates the status bar if relevant.

        Rather than printing raw crewAI log fields (task_name, tool_name,
        tool_args), this builds a plain-English sentence per event kind --
        e.g. "The full-stack engineer is writing README.md with instructions
        for running the app" instead of "write Sandbox File({'filename': ...})".

        Must run on the Textual event loop (see _handle_event's call_from_thread).
        """
        status = self.query_one(StatusPanel)
        style, glyph = EVENT_STYLES.get(event.kind, ("white", "•"))
        role = _norm_role(event.agent)
        agent_color = AGENT_COLORS.get(role, "white")
        label = AGENT_LABELS.get(role, role or None)
        prefix = f"[{agent_color}]{label}[/{agent_color}] " if label else ""
        line = f"[{style}]{glyph}[/{style}] {prefix}{self._narrate(event)}"
        self._log(line)

        if event.kind == "task_started":
            status.phase = TASK_AGENT_LABELS.get(event.task_name, "Working")
            status.active_agent = TASK_AGENT_LABELS.get(event.task_name, "-")
        elif event.kind in ("agent_started", "tool_started") and label:
            status.active_agent = label
        elif event.kind == "crew_completed":
            status.phase = "Done"
            status.active_agent = "-"
            self._log_sandbox_summary()
        elif event.kind == "crew_failed":
            status.phase = "Failed"
            status.active_agent = "-"

    def _narrate(self, event: UiEvent) -> str:
        """Turns one UiEvent into a plain-English sentence for the transcript."""
        if event.kind == "task_started":
            phrase = TASK_STARTED_PHRASES.get(event.task_name)
            label = TASK_AGENT_LABELS.get(event.task_name)
            if phrase and label:
                return f"{label} {phrase}"
            return event.text
        if event.kind == "task_completed":
            phrase = TASK_DONE_PHRASES.get(event.task_name)
            label = TASK_AGENT_LABELS.get(event.task_name)
            if phrase and label:
                return f"{label} {phrase}"
            return event.text
        if event.kind == "task_failed":
            label = TASK_AGENT_LABELS.get(event.task_name, "The crew")
            return f"{label} hit an error: {event.text}"
        if event.kind == "agent_started":
            return "started working."
        if event.kind == "agent_completed":
            return "wrapped up their part."
        if event.kind == "agent_error":
            return f"ran into an error: {event.text}"
        if event.kind == "tool_started":
            return _describe_tool_started(event.tool_name, event.tool_args)
        if event.kind == "tool_finished":
            return _describe_tool_finished(event.tool_name, event.tool_args, event.output)
        if event.kind == "tool_error":
            return f"tried to use {event.tool_name} but it failed: {event.text}"
        # crew_started / crew_completed / crew_failed: event.text is already
        # a full natural-language sentence (set at the call site).
        return event.text

    def _log_sandbox_summary(self) -> None:
        """Called once the crew finishes: lists the deliverables that landed
        in the sandbox (design doc, README, test/security reports, code) so
        the user knows exactly what was produced and where to find it,
        instead of having to go dig through the sandbox folder themselves."""
        # By this point run_crew has already imported codeagent.backend.crew
        # (which itself imports sandbox_tools), so crewai is already loaded
        # and this import is effectively free -- see the module-level NOTE.
        from codeagent.tools.sandbox_tools import SANDBOX_DIR

        if not SANDBOX_DIR.exists():
            return
        present = {p.name for p in SANDBOX_DIR.iterdir()}

        known = [
            ("README.md", "instructions for running the app"),
            ("design.md", "the system design"),
            ("test_summary.md", "unit/integration test results"),
            ("security_results.md", "penetration tests and the bandit security scan results"),
        ]
        lines = [f"  • sandbox/{name} -- {blurb}" for name, blurb in known if name in present]

        py_files = sorted(
            p.name for p in SANDBOX_DIR.iterdir() if p.suffix == ".py" and p.is_file()
        )
        if py_files:
            lines.append(f"  • {len(py_files)} Python file(s) in sandbox/: {', '.join(py_files)}")

        self._log("[bold]Here's what landed in the sandbox:[/bold]")
        for line in lines:
            self._log(line)
        if "README.md" in present:
            self._log(
                "[bold green]✓[/bold green] sandbox/README.md has instructions for running the app."
            )
        else:
            self._log(
                "[bold yellow]![/bold yellow] No README.md was written -- check sandbox/ manually for how to run it."
            )

    def on_input_submitted(self, message: Input.Submitted) -> None:
        """Textual auto-dispatches this when the user presses Enter in the #prompt Input."""
        requirements = message.value.strip()
        if not requirements:
            return

        # Hide the wordmark and reveal the status bar and transcript now that
        # there's something to show; the banner's frozen top margin (see
        # _center_banner_once) was sized for the idle screen, so leaving it
        # visible here would make it overlap/crowd the transcript instead of
        # the two sharing the screen cleanly.
        self.query_one("#banner").add_class("hidden")
        self.query_one("#status").add_class("active")
        self.query_one("#transcript-scroll").add_class("active")

        prompt = self.query_one("#prompt", Input)
        prompt.disabled = True  # prevent a second kickoff while the crew is running
        self._log(f"[bold]you:[/bold] {requirements}")
        self.run_crew(requirements)

    @work(thread=True, exclusive=True)
    def run_crew(self, requirements: str) -> None:
        """Runs the crew off the UI thread so the app stays responsive while it works.

        `exclusive=True` cancels any prior run_crew worker if a new one starts,
        though on_input_submitted already blocks re-entry via prompt.disabled.
        Imports get_topic_header and Codeagent lazily -- both pull in heavy
        dependency trees (langchain/Gemini, and crewai's full stack including
        chromadb/onnxruntime, ~7s to import) that aren't needed until a crew
        actually runs, so importing them at module load time would make the
        app take that long just to show the wordmark and input box.
        """
        from codeagent.backend.crew import Codeagent
        from codeagent.backend.main import get_topic_header
        from codeagent.tools.sandbox_tools import reset_sandbox

        # Must happen before the first UiEvent is emitted, and on this
        # background thread (see _ensure_listener_installed's docstring).
        self._ensure_listener_installed()

        try:
            self.call_from_thread(
                self._render_event,
                UiEvent(
                    "crew_started",
                    None,
                    "Setting up a clean sandbox -- resetting the folder and installing "
                    "FastAPI, SQLAlchemy, bcrypt, python-jose, pytest, and bandit.",
                ),
            )
            # The sandbox starts as a bare folder; without this the agents'
            # `uv run` tool calls have no pyproject.toml/deps and every test
            # or scan attempt fails (this was the cause of runs stalling
            # indefinitely during test_task/security_task).
            reset_sandbox()

            topic = get_topic_header(requirements)
            # "requirements" / "topic" must match the {requirements}/{topic}
            # placeholders interpolated in config/tasks.yaml and config/agents.yaml.
            Codeagent().crew().kickoff(inputs={"requirements": requirements, "topic": topic})
        except Exception as exc:  # surfaced via crew_failed-style log line
            # str(exc) alone (shown in the transcript) is often just the
            # message with no traceback -- e.g. a bare "1 validation error
            # for ...". The full traceback goes to LOG_PATH so the actual
            # failing line/call chain is recoverable after the fact.
            logging.exception("Crew run failed")
            self.call_from_thread(
                self._render_event,
                UiEvent(
                    "crew_failed",
                    None,
                    f"{exc}\n  (full traceback logged to {LOG_PATH})",
                ),
            )
        finally:
            self.call_from_thread(self._re_enable_prompt)

    def _re_enable_prompt(self) -> None:
        """Resets the input for the next request once a crew run finishes (success or error)."""
        prompt = self.query_one("#prompt", Input)
        prompt.disabled = False
        prompt.value = ""
        prompt.focus()


def main() -> None:
    """Entry point used by both `run_tui` (pyproject.toml script) and direct execution."""
    _setup_logging()
    CodeagentApp().run()


if __name__ == "__main__":
    main()
