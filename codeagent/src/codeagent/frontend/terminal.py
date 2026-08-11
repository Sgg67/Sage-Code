"""Textual chat-style terminal UI for the codeagent crew.

Replaces the old blocking-input() CLI flow in main.py with an interactive
app: the user types requirements into an Input widget, the crew runs on a
background worker thread, and crewAI's lifecycle events (from events.py)
stream into a scrolling transcript live as agents/tools do their work.
"""

# import annotations from future
from __future__ import annotations

# import logging and other important depedencies
import logging
import re
import sys
import traceback
from pathlib import Path
from typing import Any

# imporrt information related to the textual app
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

# import frontend auth screen and events
from codeagent.frontend.auth_screen import AuthScreen
from codeagent.frontend.auth_client import (
    AuthError,
    ChatSession,
    add_message,
    create_session,
    get_session_messages,
)
from codeagent.frontend.events import UiEvent, install_listener
from codeagent.frontend.history_screen import HistoryScreen

# Matches "password"/"pwd"/"pass" (with optional colon/equals/"is") followed by
# a value, so credentials typed into the chat box -- not just the dedicated
# login form -- never reach chat_history or the messages table in plaintext.
# Excludes common non-secret words (e.g. "password validation") so requests
# to build auth features aren't mangled.
# Word list for a redaction regex, not a credential.
_NON_SECRET_WORDS = (  # nosec B105
    r"(?:validation|field|policy|reset|hash(?:ing|ed)?|requirements?|"
    r"strength|input|screen|form|page|prompt|check(?:ing|er)?|rules?)"
)
_SECRET_PATTERN = re.compile(
    rf"(?i)\b(password|pwd|pass)\b\s*(?:[:=]|\bis\b)?\s*(?!{_NON_SECRET_WORDS}\b)\S+"
)


def _redact_secrets(text: str) -> str:
    return _SECRET_PATTERN.sub(r"\1: [REDACTED]", text)

# Textual takes over the whole terminal while running, so an unhandled
# exception's traceback flashes past (or is only visible after Textual
# restores the terminal and exits) -- easy to lose. Every crash, whether
# caught inside run_crew or not, gets written here so it survives after the
# app closes and can be pasted back for debugging.
LOG_DIR = Path(__file__).parents[3] / "logs"
LOG_PATH = LOG_DIR / "codeagent.log"

# Shown to the user in place of any raw exception/API error -- the actual
# error (including any secrets it might otherwise embed) goes to LOG_PATH
# only, never the transcript.
_SYSTEM_BUSY_MESSAGE = "The system is currently having difficulty. Please try again later."


# setup logging of the files
def _setup_logging() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=LOG_PATH,
        filemode="a",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    # handle the 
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

    # loop through trough the rows to show the block letters on the screen
    rows = []
    for row_idx in range(_GLYPH_HEIGHT):
        row = "  ".join(_GLYPHS[ch][row_idx] for ch in word)
        wide_row = "".join(ch * scale for ch in row).replace("█", _BLOCK)
        rows.extend([wide_row] * scale)
    return rows

# if the user is a regular role just return the role
def _norm_role(role: str | None) -> str:
    """Agent `role` strings come from YAML `>` folded scalars, which append a
    trailing newline -- strip it so role strings can be used as dict keys/
    compared reliably (crewAI exposes the raw role via `.agent_role`)."""
    return (role or "").strip()


# Keyed by each agent's normalized `role` string from config/agents.yaml (the
# value crewAI exposes on events as `agent_role`, run through _norm_role), so
# tool/agent lines are color-coded per agent.
# set the agent colors
AGENT_COLORS = {
    "Engineering Lead for the engineering team, delegating and reviewing the work of the engineers": "cyan",
    "Full Stack Engineer who can write code to achieve the design described by the engineering lead": "green",
    "An engineer with python coding skills who can write unit tests for the given code,": "yellow",
    "An engineer with a focus in security,": "magenta",
}

# set the agent labels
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


# set the tool argurments that will be provided to an agent
def _tool_arg(args: Any, key: str) -> Any:
    """tool_args is the raw kwargs dict passed to the tool call."""
    if isinstance(args, dict):
        return args.get(key)
    return None


# describe the command method instead of saying tool calls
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


# explain what the tool it called is doing
def _describe_tool_started(tool_name: str | None, args: Any) -> str:
    """Natural-language description of a sandbox tool call that just started."""
    filename = _tool_arg(args, "filename")
    command = _tool_arg(args, "command")
    package = _tool_arg(args, "package")
    # if it is the readem say that it si the readme for running the application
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


# describe to the user that the tool has finished in natural language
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


# Maps UiEvent.kind -> rich text style used for the transcript line's text.
EVENT_STYLES = {
    "crew_started": "bold white",
    "crew_completed": "bold green",
    "crew_failed": "bold red",
    "task_started": "bold blue",
    "task_completed": "bold green",
    "task_failed": "bold red",
    "agent_started": "white",
    "agent_completed": "white",
    "agent_error": "bold red",
    "tool_started": "dim white",
    "tool_finished": "dim white",
    "tool_error": "bold red",
}

# set the scale of the banner
_BANNER_SCALE = 2



# create a gradient banner class that has information regarding the layout and style of the banner
class GradientBanner(Static):
    """A large, centered "SAGE" / "CODE" block-letter wordmark, echoing the brand logo.

    `scale` defaults to _BANNER_SCALE (the full-size idle-screen banner) but
    can be overridden smaller -- e.g. AuthScreen uses scale=1 so the wordmark
    fits inside its compact card instead of the full-screen banner's height.
    """

    def __init__(self, *args: Any, scale: int = _BANNER_SCALE, **kwargs: Any) -> None:
        self._scale = scale
        super().__init__(*args, **kwargs)

    def on_mount(self) -> None:
        self.styles.width = "100%"
        self.styles.content_align = ("center", "middle")
        # Each word is _GLYPH_HEIGHT * scale rows tall, plus one blank row between them.
        word_height = _GLYPH_HEIGHT * self._scale
        self.styles.height = word_height * len(_WORDMARK_LINES) + (len(_WORDMARK_LINES) - 1)

    def render(self) -> Text:
        banner = Text()
        for i, word in enumerate(_WORDMARK_LINES):
            if i:
                banner.append("\n")
            for row in _render_block_word(word, scale=self._scale):
                banner.append(row + "\n", style=f"bold {_WORDMARK_COLOR}")
        banner.justify = "center"
        return banner


# have a status panel that shows what the current agent is doing
class StatusPanel(Static):
    """Single-line header bar showing the crew's current task and active agent.

    `phase`/`active_agent` are Textual reactives: assigning to them from
    _render_event automatically triggers a re-render, no manual refresh needed.
    """

    # make the phase reactive
    phase = reactive("Idle")
    active_agent = reactive("-")

    # render the phase of the agent
    def render(self) -> str:
        return f"[b]Phase:[/b] {self.phase}    [b]Active agent:[/b] {self.active_agent}"


# show the ui for terminal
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
        # the current chat's saved history record (None until the first
        # message of a chat is sent, at which point a session row is created
        # lazily)
        self.chat_session: ChatSession | None = None
        # short-term memory: this chat's prior turns, replayed into each new
        # crew run's requirements so the agents have context from earlier in
        # the chat
        self.chat_history: list[tuple[str, str]] = []

    # Ctrl+Q is intercepted by VS Code's integrated terminal before it reaches
    # the app, so Ctrl+C is bound instead (explicit, since the Input widget
    # can otherwise swallow the default KeyboardInterrupt-on-Ctrl+C behavior
    # while focused).
    BINDINGS = [("ctrl+c", "quit", "Quit"), ("ctrl+h", "show_history", "History")]
    ENABLE_COMMAND_PALETTE = False

    # have some standard css to make the agent look presentable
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

    # compose the results into an organized format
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

    # have a listener installed
    _listener_installed = False

    # declare an empty session
    session = None  # set once AuthScreen dismisses with a Session

    def on_mount(self) -> None:
        # Registers the brand theme so built-in widget chrome (Footer, etc.)
        # pulls from our black/blue tokens instead of Textual's default palette.
        self.register_theme(_SAGE_THEME)
        self.theme = "sage-code"

        # Gate the rest of the app behind sign-in/sign-up. The main screen's
        # own on_mount work (prompt focus, banner centering) is deferred to
        # _on_authenticated below so nothing behind AuthScreen is interactive
        # until a Session comes back.
        self.push_screen(AuthScreen(), self._on_authenticated)

    def _on_authenticated(self, session) -> None:
        self.session = session
        self.query_one("#prompt", Input).focus()

        # install_listener() is NOT called here: it lazily imports crewai.events
        # (see events.py), which pulls in crewai's full dependency tree
        # (~7s). Calling it in on_mount, on the main/UI thread, would block
        # Textual's render loop and delay the app's first frame by that much.
        # It's deferred to run_crew's background thread instead (see below).

        # Deferred to after the first layout pass, since widget .size isn't
        # settled yet inside on_mount itself. Popping AuthScreen triggers its
        # own re-layout, so one call_after_refresh here isn't enough -- it can
        # fire before that re-layout has actually settled #chat-body's final
        # size, producing a stale (often 0) offset and pinning the banner to
        # the top instead of centering it. Chaining a second one waits for
        # that follow-up layout pass too.
        self.call_after_refresh(lambda: self.call_after_refresh(self._center_banner_once))

    # function that centers the banner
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
        # this function queries for the banner
        banner = self.query_one("#banner", GradientBanner)
        # this sets the chat body
        chat_body = self.query_one("#chat-body")
        # have an offset of the banner height and size
        offset = max((chat_body.size.height - banner.size.height) // 2, 0)
        # set the margin for the banner
        banner.styles.margin = (offset, 0, 0, 0)

    # check that the listener is installed
    def _ensure_listener_installed(self) -> None:
        """Registers on crewAI's global event bus, once, on first submission.

        Must run on the background worker thread (see run_crew) -- it's what
        actually pays crewai's ~7s import cost, so doing it here instead of
        on_mount keeps that cost off the UI thread and off app startup.
        """
        # if the listener is installed return the listener
        if self._listener_installed:
            return
        # otherwise try to install the listener
        install_listener(self._handle_event)
        self._listener_installed = True

    # log the events
    def _log(self, text: str) -> None:
        """Appends one line (Rich markup allowed) to the transcript log."""
        self.query_one("#transcript", RichLog).write(text)

    # handle the given event
    def _handle_event(self, event: UiEvent) -> None:
        # Called from the crewAI event bus on the background worker thread (see
        # run_crew's thread=True); call_from_thread hands the update back to
        # Textual's own event loop so widget mutation stays thread-safe.
        self.call_from_thread(self._render_event, event)

    # renders the event on the screen
    def _render_event(self, event: UiEvent) -> None:
        """Writes one UiEvent to the transcript, in natural language, and
        updates the status bar if relevant.

        Rather than printing raw crewAI log fields (task_name, tool_name,
        tool_args), this builds a plain-English sentence per event kind --
        e.g. "The full-stack engineer is writing README.md with instructions
        for running the app" instead of "write Sandbox File({'filename': ...})".

        Must run on the Textual event loop (see _handle_event's call_from_thread).
        """

        # set the status, role and other information related to the event
        status = self.query_one(StatusPanel)
        style = EVENT_STYLES.get(event.kind, "white")
        role = _norm_role(event.agent)
        agent_color = AGENT_COLORS.get(role, "white")
        label = AGENT_LABELS.get(role, role or None)
        prefix = f"[{agent_color}]{label}[/{agent_color}] " if label else ""
        line = f"[{style}]{prefix}{self._narrate(event)}[/{style}]"
        self._log(line)

        # check what the task is currently running or completed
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

    # provide fedback to the user of what is being accomplished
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

    # log the summary that is provided to the user at the end
    def _log_sandbox_summary(self) -> None:
        """Called once the crew finishes: lists the deliverables that landed
        in the sandbox (design doc, README, test/security reports, code) so
        the user knows exactly what was produced and where to find it,
        instead of having to go dig through the sandbox folder themselves."""
        # By this point run_crew has already imported codeagent.backend.crew
        # (which itself imports sandbox_tools), so crewai is already loaded
        # and this import is effectively free -- see the module-level NOTE.
        from codeagent.tools.sandbox_tools import SANDBOX_DIR

        # if the sandbox directory does not exist return
        if not SANDBOX_DIR.exists():
            return
        # iterate through the sandbox directory
        present = {p.name for p in SANDBOX_DIR.iterdir()}

        # have a list of the different summary documents
        known = [
            ("README.md", "instructions for running the app"),
            ("design.md", "the system design"),
            ("test_summary.md", "unit/integration test results"),
            ("security_results.md", "penetration tests and the bandit security scan results"),
        ]
        lines = [f"  • sandbox/{name} -- {blurb}" for name, blurb in known if name in present]
        # have the names of teh different py files
        py_files = sorted(
            p.name for p in SANDBOX_DIR.iterdir() if p.suffix == ".py" and p.is_file()
        )
        # add the py files to the lines
        if py_files:
            lines.append(f"  • {len(py_files)} Python file(s) in sandbox/: {', '.join(py_files)}")

        # log the things in the sandbox
        self._log("[bold]Here's what landed in the sandbox:[/bold]")
        # loop through the lines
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

    # check on the input submitted
    def on_input_submitted(self, message: Input.Submitted) -> None:
        """Textual auto-dispatches this when the user presses Enter in the #prompt Input."""
        requirements = message.value.strip()
        if not requirements:
            return

        # Hide the wordmark and reveal the transcript now that there's
        # something to show; the banner's frozen top margin (see
        # _center_banner_once) was sized for the idle screen, so leaving it
        # visible here would make it overlap/crowd the transcript instead of
        # the two sharing the screen cleanly. The status bar (Phase/Active
        # agent) is only meaningful once the full build crew is running --
        # see run_crew, which activates it once guard.intent == "build" is
        # known, instead of unconditionally here.
        self.query_one("#banner").add_class("hidden")
        self.query_one("#transcript-scroll").add_class("active")
        # Reset from any prior build run's status; run_crew re-activates
        # this if the new request also turns out to need the build crew.
        self.query_one("#status").remove_class("active")

        prompt = self.query_one("#prompt", Input)
        prompt.disabled = True  # prevent a second kickoff while the crew is running
        prompt.value = ""
        self._log(f"[bold]you:[/bold] {_redact_secrets(requirements)}")
        self.run_crew(requirements)

    # open the history screen so the user can resume or delete a past chat
    def action_show_history(self) -> None:
        if self.session is None:
            return
        self.push_screen(HistoryScreen(self.session), self._on_history_dismissed)

    def _on_history_dismissed(self, chat: ChatSession | None) -> None:
        if chat is None:
            return
        if chat.id == -1:
            # "New chat" was picked: drop any in-progress chat and reset the
            # screen back to the idle state, same as app startup -- clearing
            # the transcript so the old conversation doesn't linger in the
            # same box as the new one.
            self.chat_session = None
            self.chat_history = []
            self.query_one("#transcript", RichLog).clear()
            self.query_one("#transcript-scroll").remove_class("active")
            self.query_one("#status").remove_class("active")
            self.query_one("#banner").remove_class("hidden")
            self.query_one("#prompt", Input).focus()
            return
        self._resume_chat(chat)

    @work(thread=True, exclusive=True, group="resume_chat")
    def _resume_chat(self, chat: ChatSession) -> None:
        """Loads a saved chat's messages as this run's short-term memory and
        replays them into the transcript so the user can see where they left off."""
        try:
            messages = get_session_messages(self.session, chat.id)
        except AuthError as exc:
            self.call_from_thread(self._log, f"[bold red]Could not load chat: {exc}[/bold red]")
            return

        self.chat_session = chat
        self.chat_history = [(m.role, m.content) for m in messages]

        def _replay() -> None:
            self.query_one("#banner").add_class("hidden")
            self.query_one("#transcript-scroll").add_class("active")
            self.query_one("#transcript", RichLog).clear()
            self._log(f"[bold]Resumed:[/bold] {chat.title}")
            for role, content in self.chat_history:
                who = "you" if role == "user" else "sage"
                self._log(f"[bold]{who}:[/bold] {content}")

        self.call_from_thread(_replay)

    @work(thread=True, exclusive=True, group="run_crew")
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
        from codeagent.backend.guardrail import screen_requirements
        from codeagent.backend.main import answer_question, get_topic_header

        # Lazily create the chat's history row on its first message, and
        # persist this turn -- this is what powers the history list/delete
        # UI and gives future turns in this chat their short-term memory.
        self._ensure_chat_session(requirements)
        self._save_message("user", requirements)

        # Short-term memory: fold this chat's prior turns into the
        # requirements text handed to the crew, so the agents have context
        # from earlier in the conversation instead of starting cold each time.
        prompted_requirements = self._with_chat_history(requirements)

        # Screen the request before it reaches Gemini or the crew. Any
        # failure here (e.g. a bad/expired API key) must not leave the UI
        # silently hanging -- surface a friendly message and re-enable the
        # prompt instead of letting the exception vanish on this worker thread.
        try:
            guard = screen_requirements(prompted_requirements)
        except Exception:
            logging.exception("screen_requirements failed")
            self._save_message("assistant", _SYSTEM_BUSY_MESSAGE)
            self.call_from_thread(self._log, f"[bold]sage:[/bold] {_SYSTEM_BUSY_MESSAGE}")
            self.call_from_thread(self._re_enable_prompt)
            return

        if not guard.allowed:
            friendly_message = guard.message
            self._save_message("assistant", friendly_message)
            self.call_from_thread(self._log, f"[bold]sage:[/bold] {friendly_message}")
            self.call_from_thread(self._re_enable_prompt)
            return

        if guard.intent == "answer":
            # A standalone coding/security question -- answer it directly
            # instead of resetting the sandbox and running the full
            # design/build/test/security crew for something that isn't
            # asking for an application to be built.
            assistant_summary = None
            try:
                assistant_summary = answer_question(prompted_requirements)
                self.call_from_thread(self._log, f"[bold]sage:[/bold] {assistant_summary}")
            except Exception:
                logging.exception("answer_question failed")
                assistant_summary = _SYSTEM_BUSY_MESSAGE
                self.call_from_thread(self._log, f"[bold]sage:[/bold] {_SYSTEM_BUSY_MESSAGE}")
            finally:
                if assistant_summary is not None:
                    self._save_message("assistant", assistant_summary)
                self.call_from_thread(self._re_enable_prompt)
            return

        # intent == "build": run the full design/build/test/security crew.
        # Imported here (not at module/function top) since these pull in
        # crewai's whole dependency tree (~7s) -- only pay that cost when a
        # build is actually happening, not for a direct-answer question.
        from codeagent.backend.crew import Codeagent
        from codeagent.tools.sandbox_tools import reset_sandbox

        # The status bar (Phase/Active agent) is only meaningful for an
        # actual crew run -- activate it here rather than unconditionally
        # on every submission (see on_input_submitted).
        self.call_from_thread(self.query_one("#status").add_class, "active")

        # Must happen before the first UiEvent is emitted, and on this
        # background thread (see _ensure_listener_installed's docstring).
        self._ensure_listener_installed()

        assistant_summary = None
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
            result = Codeagent().crew().kickoff(
                inputs={"requirements": prompted_requirements, "topic": topic}
            )
            assistant_summary = str(result)
        except Exception:  # surfaced via crew_failed-style log line
            # The raw exception (which can include API error bodies, stack
            # frames, etc.) never reaches the transcript -- only a friendly
            # message does. The full traceback goes to LOG_PATH so the actual
            # failing line/call chain is recoverable after the fact.
            logging.exception("Crew run failed")
            assistant_summary = _SYSTEM_BUSY_MESSAGE
            self.call_from_thread(
                self._render_event,
                UiEvent("crew_failed", None, _SYSTEM_BUSY_MESSAGE),
            )
        finally:
            if assistant_summary is not None:
                self._save_message("assistant", assistant_summary)
            self.call_from_thread(self._re_enable_prompt)

    def _ensure_chat_session(self, requirements: str) -> None:
        """Creates a history row for this chat the first time a message is
        sent in it, using the first ~60 chars of the requirements as a title."""
        if self.chat_session is not None or self.session is None:
            return
        requirements = _redact_secrets(requirements)
        title = requirements if len(requirements) <= 60 else requirements[:57] + "..."
        try:
            self.chat_session = create_session(self.session, title=title)
        except AuthError as exc:
            logging.warning("Could not create chat session: %s", exc)

    def _save_message(self, role: str, content: str) -> None:
        """Persists one turn to the current chat's history (short/long-term memory)."""
        content = _redact_secrets(content)
        self.chat_history.append((role, content))
        if self.chat_session is None or self.session is None:
            return
        try:
            add_message(self.session, self.chat_session.id, role, content)
        except AuthError as exc:
            logging.warning("Could not save chat message: %s", exc)

    def _with_chat_history(self, requirements: str) -> str:
        """Prepends this chat's prior turns to the requirements text so the
        crew has short-term memory of earlier requests in the same chat."""
        prior_turns = self.chat_history[:-1]  # exclude the turn just appended
        if not prior_turns:
            return requirements
        history_lines = [
            f"- {'User' if role == 'user' else 'Assistant'}: {content}" for role, content in prior_turns
        ]
        history_block = "\n".join(history_lines)
        return (
            "Conversation so far (for context -- do not repeat this back):\n"
            f"{history_block}\n\n"
            f"Latest request: {requirements}"
        )

    # reset the input for the next request so the screen is not cluttered
    def _re_enable_prompt(self) -> None:
        """Resets the input for the next request once a crew run finishes (success or error)."""
        prompt = self.query_one("#prompt", Input)
        prompt.disabled = False
        prompt.value = ""
        prompt.focus()


# main terminal app
def main() -> None:
    """Entry point used by both `run_tui` (pyproject.toml script) and direct execution."""
    _setup_logging()
    CodeagentApp().run()


# run main function which is the app
if __name__ == "__main__":
    main()
