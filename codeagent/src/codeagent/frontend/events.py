"""Bridges crewAI's event bus into the Textual UI.

crew.kickoff() runs synchronously on a background worker thread (see
terminal.py's run_crew), but crewAI's global event bus fires callbacks
on that same thread. This module converts each crewAI lifecycle event into a
plain UiEvent record and calls the app-supplied `on_event` callback, which
terminal.py wraps in App.call_from_thread so the resulting widget updates
happen safely back on Textual's own event loop.

`crewai.events` is imported lazily (see _build_listener_class below), not at
module level: `import crewai` pulls in its whole dependency tree (chromadb,
langchain, onnxruntime, ...), which takes several seconds. Since this module
is imported by terminal.py at app startup, a module-level crewai import would
make the TUI take that long just to show its first frame.
"""

# import annotations from future
from __future__ import annotations

# import dataclass and typing
from dataclasses import dataclass
from typing import Any, Callable


# setup a ui event
@dataclass
class UiEvent:
    """A crewAI lifecycle event, normalized for display in the transcript.

    kind: one of the *_started/*_completed/*_failed strings used as keys
        into terminal.py's EVENT_STYLES (e.g. "task_started", "tool_finished").
    agent: the acting agent's `role` string from agents.yaml, or None for
        crew/task-level events that aren't tied to a single agent.
    text: a raw, human-readable fallback summary (used as-is for crew-level
        events; task/tool events additionally carry the structured fields
        below so terminal.py can phrase them in natural language instead of
        printing raw tool names/args).
    task_name: the short `name:` key from tasks.yaml (e.g. "code_task"),
        present on task_* and tool_* events.
    tool_name: the @tool()-declared name (e.g. "write Sandbox File"),
        present on tool_* events.
    tool_args: the raw kwargs passed to the tool call, present on tool_*
        events (e.g. {"filename": "README.md", "content": "..."}).
    output: the tool/agent/task's raw output or error, present on
        *_completed/*_failed/tool_finished/tool_error events.
    """
    # set attributes of an agent
    kind: str
    agent: str | None
    text: str
    task_name: str | None = None
    tool_name: str | None = None
    tool_args: Any = None
    output: Any = None


# set the role of the agent
def _agent_role(event: Any) -> str | None:
    """crewAI events expose the acting agent via `.agent_role`; absent on crew/task events."""
    return getattr(event, "agent_role", None)


# preview the output
def _preview(value: Any, limit: int = 300) -> str:
    """Truncates long tool/agent output so a single transcript line stays readable."""
    text = str(value)
    return text if len(text) <= limit else text[:limit] + "…"


# have a listener class
_listener_class: type | None = None


# create a listener class
def _get_listener_class() -> type:
    """Builds (once) and caches the TranscriptEventListener class.

    Deferred to first call rather than defined at module level, since the
    class body needs `crewai.events` types at class-creation time -- and
    `import crewai` is the multi-second cost this module exists to avoid
    paying just to show the TUI's first frame.
    """
    # set up a global listener class variable
    global _listener_class
    # if the listener class does not exist return ma listener class
    if _listener_class is not None:
        return _listener_class

    # import crewai events 
    from crewai.events import (
        AgentExecutionCompletedEvent,
        AgentExecutionErrorEvent,
        AgentExecutionStartedEvent,
        BaseEventListener,
        CrewKickoffCompletedEvent,
        CrewKickoffFailedEvent,
        CrewKickoffStartedEvent,
        TaskCompletedEvent,
        TaskFailedEvent,
        TaskStartedEvent,
        ToolUsageErrorEvent,
        ToolUsageFinishedEvent,
        ToolUsageStartedEvent,
    )

    # have an event listener classs
    class TranscriptEventListener(BaseEventListener):
        """Subscribes to crewAI's global event bus and forwards each event as a UiEvent.

        One listener instance is created per app lifetime (see terminal.py's
        run_crew, which installs it once on first submission). BaseEventListener.__init__
        registers `setup_listeners` on the bus automatically, so simply
        constructing this class is enough to start receiving events.
        """

        def __init__(self, on_event: Callable[[UiEvent], None]) -> None:
            super().__init__()
            self.on_event = on_event
        # setup an event listener
        def setup_listeners(self, bus) -> None:
            # Crew-level: overall kickoff lifecycle.
            @bus.on(CrewKickoffStartedEvent)
            # start the crew
            def _crew_started(source, event):
                self.on_event(
                    UiEvent(
                        "crew_started",
                        None,
                        "The crew is starting: engineering lead, full-stack engineer, "
                        "test engineer, and security engineer will work through the "
                        "design, code, tests, and security review in order.",
                    )
                )
            # crew is completed
            @bus.on(CrewKickoffCompletedEvent)
            def _crew_completed(source, event):
                self.on_event(
                    UiEvent(
                        "crew_completed",
                        None,
                        "All done -- the crew finished designing, building, testing, "
                        "and reviewing the app.",
                        output=event.output,
                    )
                )
            # crew failed
            @bus.on(CrewKickoffFailedEvent)
            def _crew_failed(source, event):
                self.on_event(UiEvent("crew_failed", None, str(event.error)))

            # Task-level: drives the status panel's "Phase" field (see terminal.py._render_event).
            # `text` here is just a fallback; terminal.py phrases these from task_name instead.
            @bus.on(TaskStartedEvent)
            def _task_started(source, event):
                self.on_event(
                    UiEvent(
                        "task_started", None, event.task_name or "task", task_name=event.task_name
                    )
                )
            # ui updates when the task completes
            @bus.on(TaskCompletedEvent)
            def _task_completed(source, event):
                self.on_event(
                    UiEvent(
                        "task_completed", None, event.task_name or "task", task_name=event.task_name
                    )
                )

            # ui updates when the task fails
            @bus.on(TaskFailedEvent)
            def _task_failed(source, event):
                self.on_event(
                    UiEvent(
                        "task_failed",
                        None,
                        str(event.error),
                        task_name=event.task_name,
                        output=event.error,
                    )
                )

            # Agent-level: which agent (engineering_lead, full_stack_engineer, ...) is active.
            @bus.on(AgentExecutionStartedEvent)
            def _agent_started(source, event):
                self.on_event(UiEvent("agent_started", _agent_role(event), "started working"))

            # Agent completes and ui updates
            @bus.on(AgentExecutionCompletedEvent)
            def _agent_completed(source, event):
                self.on_event(
                    UiEvent(
                        "agent_completed",
                        _agent_role(event),
                        _preview(event.output),
                        output=event.output,
                    )
                )

            # throws an agent error
            @bus.on(AgentExecutionErrorEvent)
            def _agent_error(source, event):
                self.on_event(
                    UiEvent("agent_error", _agent_role(event), str(event.error), output=event.error)
                )

            # Tool-level: surfaces sandbox_tools.py calls (read/write/list/run) as they happen.
            @bus.on(ToolUsageStartedEvent)
            def _tool_started(source, event):
                self.on_event(
                    UiEvent(
                        "tool_started",
                        _agent_role(event),
                        f"{event.tool_name}({_preview(event.tool_args, 120)})",
                        task_name=event.task_name,
                        tool_name=event.tool_name,
                        tool_args=event.tool_args,
                    )
                )

            # check that an agents particular tool finished
            @bus.on(ToolUsageFinishedEvent)
            def _tool_finished(source, event):
                self.on_event(
                    UiEvent(
                        "tool_finished",
                        _agent_role(event),
                        f"{event.tool_name} -> {_preview(event.output, 200)}",
                        task_name=event.task_name,
                        tool_name=event.tool_name,
                        tool_args=event.tool_args,
                        output=event.output,
                    )
                )
            # show that there is an error that happens with the tool
            @bus.on(ToolUsageErrorEvent)
            def _tool_error(source, event):
                self.on_event(
                    UiEvent(
                        "tool_error",
                        _agent_role(event),
                        f"{event.tool_name} failed: {event.error}",
                        task_name=event.task_name,
                        tool_name=event.tool_name,
                        tool_args=event.tool_args,
                        output=event.error,
                    )
                )
    # add a transcript listener
    _listener_class = TranscriptEventListener
    # return the listener class
    return _listener_class


# install the listener
def install_listener(on_event: Callable[[UiEvent], None]) -> Any:
    """Creates a listener; BaseEventListener.__init__ registers it on crewai_event_bus.

    Call once per app lifetime (terminal.py does this on first submission,
    from the background worker thread) -- the listener stays registered on
    crewAI's process-wide event bus for the app's lifetime.
    """
    # call and return the listener class
    listener_class = _get_listener_class()
    return listener_class(on_event)
