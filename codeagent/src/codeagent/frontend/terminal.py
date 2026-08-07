"""Textual chat-style terminal UI for the codeagent crew.

Replaces the old blocking-input() CLI flow in main.py with an interactive
app: the user types requirements into an Input widget, the crew runs on a
background worker thread, and crewAI's lifecycle events (from events.py)
stream into a scrolling transcript live as agents/tools do their work.
"""

from __future__ import annotations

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

from codeagent.crew import Codeagent
from codeagent.frontend.events import UiEvent, install_listener
from codeagent.tools.sandbox_tools import reset_sandbox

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

# Keyed by each agent's `role` string from config/agents.yaml (the value crewAI
# exposes on events as `agent_role`), so tool/agent lines are color-coded per agent.
AGENT_COLORS = {
    "Engineering Lead for the engineering team, delegating and reviewing the work of the engineers": "cyan",
    "Full Stack Engineer who can write code to achieve the design described by the engineering lead": "green",
    "An engineer with python coding skills who can write unit tests for the given code,": "yellow",
    "An engineer with a focus in security,": "magenta",
}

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
        align-vertical: middle;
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

    def on_mount(self) -> None:
        # Registers the brand theme so built-in widget chrome (Footer, etc.)
        # pulls from our black/blue tokens instead of Textual's default palette.
        self.register_theme(_SAGE_THEME)
        self.theme = "sage-code"

        # Registers on crewAI's global event bus for the lifetime of the app;
        # every crew.kickoff() call afterwards (see run_crew) will stream events here.
        install_listener(self._handle_event)
        self.query_one("#prompt", Input).focus()

    def _log(self, text: str) -> None:
        """Appends one line (Rich markup allowed) to the transcript log."""
        self.query_one("#transcript", RichLog).write(text)

    def _handle_event(self, event: UiEvent) -> None:
        # Called from the crewAI event bus on the background worker thread (see
        # run_crew's thread=True); call_from_thread hands the update back to
        # Textual's own event loop so widget mutation stays thread-safe.
        self.call_from_thread(self._render_event, event)

    def _render_event(self, event: UiEvent) -> None:
        """Writes one UiEvent to the transcript and updates the status bar if relevant.

        Must run on the Textual event loop (see _handle_event's call_from_thread).
        """
        status = self.query_one(StatusPanel)
        style, glyph = EVENT_STYLES.get(event.kind, ("white", "•"))
        agent_color = AGENT_COLORS.get(event.agent or "", "white")
        prefix = f"[{agent_color}]{event.agent}[/{agent_color}] " if event.agent else ""
        self._log(f"[{style}]{glyph}[/{style}] {prefix}{event.text}")

        if event.kind == "task_started":
            status.phase = event.text
        elif event.kind in ("agent_started", "tool_started") and event.agent:
            status.active_agent = event.agent
        elif event.kind == "crew_completed":
            status.phase = "Done"
            status.active_agent = "-"
        elif event.kind == "crew_failed":
            status.phase = "Failed"
            status.active_agent = "-"

    def on_input_submitted(self, message: Input.Submitted) -> None:
        """Textual auto-dispatches this when the user presses Enter in the #prompt Input."""
        requirements = message.value.strip()
        if not requirements:
            return

        # Reveal the status bar and transcript now that there's something to
        # show; they stay hidden (display: none, set in CSS) on first launch
        # so the initial screen is just the wordmark and input.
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
        Imports get_topic_header lazily to avoid pulling langchain/Gemini at
        module import time (keeps `textual run terminal.py`-style tooling fast).
        """
        from codeagent.main import get_topic_header

        try:
            self.call_from_thread(
                self._render_event,
                UiEvent("crew_started", None, "Initializing sandbox (uv project + pytest/bandit)…"),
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
            self.call_from_thread(
                self._render_event, UiEvent("crew_failed", None, str(exc))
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
    CodeagentApp().run()


if __name__ == "__main__":
    main()
