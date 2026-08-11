"""History screen: lists a user's saved chat sessions, previewing each
chat's first question/answer. Clicking a chat asks for delete confirmation;
Resume/New chat/Close are explicit buttons for the selected row.
"""

from __future__ import annotations

from typing import Any

from textual import work
from textual.app import ComposeResult
from textual.containers import Center, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Label, ListItem, ListView, Static

from codeagent.frontend.auth_client import (
    AuthError,
    ChatMessage,
    ChatSession,
    Session,
    delete_session,
    get_session_messages,
    list_sessions,
)

# How much of a question/answer to show per row before truncating, so a long
# message doesn't blow out the row height in the fixed-size history card.
_PREVIEW_CHARS = 70


def _truncate(text: str, limit: int = _PREVIEW_CHARS) -> str:
    text = " ".join(text.split())  # collapse newlines/whitespace for a single-line preview
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _preview_lines(messages: list[ChatMessage]) -> tuple[str, str]:
    """Returns (question, answer) preview strings for a chat's first Q/A pair."""
    question = next((m.content for m in messages if m.role == "user"), "")
    answer = next((m.content for m in messages if m.role == "assistant"), "")
    return _truncate(question), _truncate(answer)


class HistoryScreen(ModalScreen[ChatSession | None]):
    """Shows the current user's chat history. Dismisses with the ChatSession
    to resume, or None if the user closes it / starts a new chat instead."""

    DEFAULT_CSS = """
    HistoryScreen {
        align: center middle;
    }

    #history-card {
        width: 80;
        height: 34;
        border: round #2f8fe0;
        background: #000000;
        padding: 1 2;
    }

    #history-title {
        width: 100%;
        content-align: center middle;
        color: #5fd7ff;
        text-style: bold;
        padding-bottom: 1;
    }

    #history-list {
        height: 1fr;
        border: tall #2f8fe0;
        background: #000000;
    }

    #history-list ListItem {
        height: auto;
        padding: 0 1;
        border-bottom: solid #1c3c52;
    }

    #history-list ListItem Vertical {
        height: auto;
    }

    .history-question {
        height: 1;
        color: #5fd7ff;
        text-style: bold;
    }

    .history-answer {
        height: 1;
        color: #8fb7cc;
    }

    #history-empty {
        width: 100%;
        content-align: center middle;
        color: #2f8fe0;
        padding: 1;
        display: none;
    }

    #history-empty.visible {
        display: block;
    }

    #history-buttons {
        width: 100%;
        height: auto;
        align: center middle;
        padding-top: 1;
    }

    #history-buttons Button {
        margin: 0 1;
    }

    #confirm-delete {
        width: 100%;
        height: auto;
        align: center middle;
        padding-top: 1;
        display: none;
    }

    #confirm-delete.visible {
        display: block;
    }

    #confirm-delete-text {
        width: 100%;
        content-align: center middle;
        color: #ff5f5f;
        padding-bottom: 1;
    }

    #history-error {
        width: 100%;
        content-align: center middle;
        color: #ff5f5f;
        padding-bottom: 1;
        display: none;
    }

    #history-error.visible {
        display: block;
    }

    #confirm-delete-buttons {
        width: 100%;
        height: auto;
        align: center middle;
    }

    #confirm-delete-buttons Button {
        margin: 0 1;
    }
    """

    BINDINGS = [("escape", "close", "Close")]

    def __init__(self, session: Session, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._auth_session = session
        self._chats: list[ChatSession] = []
        self._pending_delete: ChatSession | None = None

    def compose(self) -> ComposeResult:
        with Center():
            with Vertical(id="history-card"):
                yield Static("Chat history", id="history-title")
                yield Static("", id="history-error")
                yield ListView(id="history-list")
                yield Static("No saved chats yet.", id="history-empty")
                with Vertical(id="confirm-delete"):
                    yield Static("", id="confirm-delete-text")
                    with Center(id="confirm-delete-buttons"):
                        yield Button("Delete", id="confirm-delete-yes", variant="error")
                        yield Button("Cancel", id="confirm-delete-no")
                with Center(id="history-buttons"):
                    yield Button("Resume", id="resume-chat", variant="primary")
                    yield Button("New chat", id="new-chat")
                    yield Button("Close", id="close")

    def on_mount(self) -> None:
        self._load_chats()

    @work(thread=True, exclusive=True, group="load_chats")
    def _load_chats(self) -> None:
        try:
            chats = list_sessions(self._auth_session)
        except AuthError:
            chats = []

        previews: dict[int, tuple[str, str]] = {}
        for chat in chats:
            try:
                messages = get_session_messages(self._auth_session, chat.id)
            except AuthError:
                messages = []
            previews[chat.id] = _preview_lines(messages)

        self.app.call_from_thread(self._populate, chats, previews)

    def _populate(self, chats: list[ChatSession], previews: dict[int, tuple[str, str]]) -> None:
        self._chats = chats
        list_view = self.query_one("#history-list", ListView)
        list_view.clear()
        empty = self.query_one("#history-empty", Static)
        if not chats:
            empty.add_class("visible")
            return
        empty.remove_class("visible")
        for chat in chats:
            question, answer = previews.get(chat.id, ("", ""))
            item = Vertical(
                Label(f"Q: {question}" if question else chat.title, classes="history-question"),
                Label(f"A: {answer}" if answer else "(no response yet)", classes="history-answer"),
            )
            list_view.append(ListItem(item, name=str(chat.id)))

    def _selected_chat(self) -> ChatSession | None:
        list_view = self.query_one("#history-list", ListView)
        if list_view.index is None or list_view.index >= len(self._chats):
            return None
        return self._chats[list_view.index]

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        chat = self._selected_chat()
        if chat is None:
            return
        self._clear_error()
        self._pending_delete = chat
        text = self.query_one("#confirm-delete-text", Static)
        text.update(f'Delete "{chat.title}"? This cannot be undone.')
        self.query_one("#confirm-delete").add_class("visible")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "close":
            self.dismiss(None)
        elif event.button.id == "new-chat":
            self.dismiss(ChatSession(id=-1, title="New chat"))
        elif event.button.id == "resume-chat":
            chat = self._selected_chat()
            if chat is not None:
                self.dismiss(chat)
        elif event.button.id == "confirm-delete-yes":
            self._delete_pending()
        elif event.button.id == "confirm-delete-no":
            self._pending_delete = None
            self.query_one("#confirm-delete").remove_class("visible")
            self.query_one("#history-list", ListView).index = None

    @work(thread=True, exclusive=True, group="delete_pending")
    def _delete_pending(self) -> None:
        chat = self._pending_delete
        if chat is None:
            return
        try:
            delete_session(self._auth_session, chat.id)
        except AuthError as exc:
            # Surface the failure instead of silently leaving the chat in
            # the list with no feedback -- this previously looked exactly
            # like "delete does nothing."
            self.app.call_from_thread(self._show_error, f"Could not delete chat: {exc}")
            return
        self._pending_delete = None
        self.app.call_from_thread(self.query_one("#confirm-delete").remove_class, "visible")
        self.app.call_from_thread(self._clear_error)
        # _load_chats is itself a @work-decorated method; call it on the
        # Textual (main) thread so Textual schedules it as a proper worker
        # rather than running it inline on this background thread.
        self.app.call_from_thread(self._load_chats)

    def _show_error(self, message: str) -> None:
        error = self.query_one("#history-error", Static)
        error.update(message)
        error.add_class("visible")

    def _clear_error(self) -> None:
        error = self.query_one("#history-error", Static)
        error.update("")
        error.remove_class("visible")

    def action_close(self) -> None:
        self.dismiss(None)
