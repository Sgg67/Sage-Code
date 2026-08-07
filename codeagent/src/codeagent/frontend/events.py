"""Bridges crewAI's event bus into the Textual UI.

crew.kickoff() runs synchronously on a background worker thread (see
terminal.py's run_crew), but crewAI's global event bus fires callbacks
on that same thread. This module converts each crewAI lifecycle event into a
plain UiEvent record and calls the app-supplied `on_event` callback, which
terminal.py wraps in App.call_from_thread so the resulting widget updates
happen safely back on Textual's own event loop.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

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


@dataclass
class UiEvent:
    """A crewAI lifecycle event, normalized for display in the transcript.

    kind: one of the *_started/*_completed/*_failed strings used as keys
        into terminal.py's EVENT_STYLES (e.g. "task_started", "tool_finished").
    agent: the acting agent's `role` string from agents.yaml, or None for
        crew/task-level events that aren't tied to a single agent.
    text: human-readable summary already formatted for the log line.
    """

    kind: str
    agent: str | None
    text: str


def _agent_role(event: Any) -> str | None:
    """crewAI events expose the acting agent via `.agent_role`; absent on crew/task events."""
    return getattr(event, "agent_role", None)


def _preview(value: Any, limit: int = 300) -> str:
    """Truncates long tool/agent output so a single transcript line stays readable."""
    text = str(value)
    return text if len(text) <= limit else text[:limit] + "…"


class TranscriptEventListener(BaseEventListener):
    """Subscribes to crewAI's global event bus and forwards each event as a UiEvent.

    One listener instance is created per crew run (see terminal.py's on_mount).
    BaseEventListener.__init__ registers `setup_listeners` on the bus automatically,
    so simply constructing this class is enough to start receiving events.
    """

    def __init__(self, on_event: Callable[[UiEvent], None]) -> None:
        super().__init__()
        self.on_event = on_event

    def setup_listeners(self, bus) -> None:
        # Crew-level: overall kickoff lifecycle.
        @bus.on(CrewKickoffStartedEvent)
        def _crew_started(source, event):
            self.on_event(UiEvent("crew_started", None, "Crew started"))

        @bus.on(CrewKickoffCompletedEvent)
        def _crew_completed(source, event):
            self.on_event(UiEvent("crew_completed", None, _preview(event.output, 2000)))

        @bus.on(CrewKickoffFailedEvent)
        def _crew_failed(source, event):
            self.on_event(UiEvent("crew_failed", None, str(event.error)))

        # Task-level: drives the status panel's "Phase" field (see terminal.py._render_event).
        @bus.on(TaskStartedEvent)
        def _task_started(source, event):
            self.on_event(UiEvent("task_started", None, event.task_name or "task"))

        @bus.on(TaskCompletedEvent)
        def _task_completed(source, event):
            self.on_event(UiEvent("task_completed", None, event.task_name or "task"))

        @bus.on(TaskFailedEvent)
        def _task_failed(source, event):
            self.on_event(UiEvent("task_failed", None, str(event.error)))

        # Agent-level: which agent (engineering_lead, full_stack_engineer, ...) is active.
        @bus.on(AgentExecutionStartedEvent)
        def _agent_started(source, event):
            self.on_event(UiEvent("agent_started", _agent_role(event), "started working"))

        @bus.on(AgentExecutionCompletedEvent)
        def _agent_completed(source, event):
            self.on_event(UiEvent("agent_completed", _agent_role(event), _preview(event.output)))

        @bus.on(AgentExecutionErrorEvent)
        def _agent_error(source, event):
            self.on_event(UiEvent("agent_error", _agent_role(event), str(event.error)))

        # Tool-level: surfaces sandbox_tools.py calls (read/write/list/run) as they happen.
        @bus.on(ToolUsageStartedEvent)
        def _tool_started(source, event):
            self.on_event(
                UiEvent(
                    "tool_started",
                    _agent_role(event),
                    f"{event.tool_name}({_preview(event.tool_args, 120)})",
                )
            )

        @bus.on(ToolUsageFinishedEvent)
        def _tool_finished(source, event):
            self.on_event(
                UiEvent(
                    "tool_finished",
                    _agent_role(event),
                    f"{event.tool_name} -> {_preview(event.output, 200)}",
                )
            )

        @bus.on(ToolUsageErrorEvent)
        def _tool_error(source, event):
            self.on_event(
                UiEvent("tool_error", _agent_role(event), f"{event.tool_name} failed: {event.error}")
            )


def install_listener(on_event: Callable[[UiEvent], None]) -> TranscriptEventListener:
    """Creates a listener; BaseEventListener.__init__ registers it on crewai_event_bus.

    Call once per crew run (terminal.py does this in on_mount) — the listener
    stays registered on crewAI's process-wide event bus for the app's lifetime.
    """
    return TranscriptEventListener(on_event)
