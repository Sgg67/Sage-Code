"""Sign-in / sign-up screen shown before the main chat terminal.

Reuses the same GradientBanner and black/blue theme as CodeagentApp's idle
screen (see terminal.py) so this reads as the front door of the same app,
not a bolted-on login form.
"""

from __future__ import annotations

from typing import Any

from textual import work
from textual.app import ComposeResult
from textual.containers import Center, Horizontal, Vertical
from textual.message import Message
from textual.screen import Screen
from textual.widgets import Button, Input, Static

from codeagent.frontend.auth_client import AuthError, Session, ensure_api_server_running, sign_in, sign_up


class AuthScreen(Screen[Session]):
    """Collects credentials and authenticates against the FastAPI auth
    backend, then dismisses itself with the resulting Session."""

    DEFAULT_CSS = """
    AuthScreen {
        background: #000000;
        align: center middle;
    }

    #auth-banner {
        width: 100%;
        content-align: center middle;
        margin-bottom: 1;
    }

    #auth-card {
        width: 50;
        height: auto;
        border: round #2f8fe0;
        background: #000000;
        padding: 1 3;
    }

    #auth-subtitle {
        width: 100%;
        content-align: center middle;
        color: #2f8fe0;
        padding-bottom: 1;
    }

    .auth-field, .auth-password-row {
        width: 100%;
        height: 3;
        background: #000000;
        border: tall #2f8fe0;
        margin-bottom: 1;
    }

    .auth-field:focus {
        border: tall #5fd7ff;
    }

    /* Border lives on the row itself so the Input and the eye toggle sit
       inside one continuous box instead of the toggle looking like a
       separate control bolted on the side. */
    .auth-password-row {
        padding: 0;
    }

    .auth-password-row:focus-within {
        border: tall #5fd7ff;
    }

    .auth-password-row Input {
        width: 1fr;
        height: 100%;
        background: #000000;
        border: none;
        margin-bottom: 0;
    }

    /* #id selectors, not just a class, so these beat Button's own
       Button.-style-default rules (type+class always outranks a bare
       class in Textual's CSS specificity) -- with only .auth-password-toggle
       the button kept falling back to the default $surface/$text greys,
       which is why the toggle looked like a plain dark block. */
    #toggle-password, #toggle-confirm-password {
        width: 6;
        min-width: 6;
        height: 100%;
        background: #000000 0%;
        background-tint: #000000 0%;
        color: #5fd7ff;
        border: none;
        border-top: none;
        border-bottom: none;
        outline: none;
        content-align: center middle;
        text-style: bold;
    }

    #toggle-password:hover, #toggle-confirm-password:hover {
        background: #0a2436 0%;
        background-tint: #0a2436 0%;
        color: #ffffff;
        text-style: bold;
    }

    #toggle-password:focus, #toggle-confirm-password:focus {
        text-style: bold reverse;
    }

    #auth-error {
        width: 100%;
        color: #ff5f5f;
        content-align: center middle;
        padding-bottom: 1;
        display: none;
    }

    #auth-error.visible {
        display: block;
    }

    #auth-buttons {
        width: 100%;
        height: auto;
        align: center middle;
    }

    #auth-buttons Button {
        margin: 0 1;
    }

    #auth-toggle {
        width: 100%;
        content-align: center middle;
        color: #2f8fe0;
        padding-top: 1;
    }
    """

    BINDINGS = [("ctrl+c", "quit", "Quit")]

    class Authenticated(Message):
        """Posted once sign-in succeeds; carries the resulting Session."""

        def __init__(self, session: Session) -> None:
            self.session = session
            super().__init__()

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._mode = "sign_in"  # or "sign_up"

    def compose(self) -> ComposeResult:
        # Imported here rather than at module level: terminal.py imports
        # AuthScreen at module level too, and importing GradientBanner back
        # from terminal.py up there would create a circular import.
        from codeagent.frontend.terminal import GradientBanner

        with Center():
            with Vertical(id="auth-card"):
                yield GradientBanner(id="auth-banner", scale=1)
                yield Static("Sign in to continue", id="auth-subtitle")
                yield Static("", id="auth-error")
                yield Input(placeholder="Username", id="username", classes="auth-field")
                yield Input(placeholder="Email", id="email", classes="auth-field")
                with Horizontal(classes="auth-password-row"):
                    yield Input(placeholder="Password", password=True, id="password")
                    yield Button("show", id="toggle-password", classes="auth-password-toggle")
                with Horizontal(classes="auth-password-row", id="confirm-row"):
                    yield Input(placeholder="Confirm password", password=True, id="confirm_password")
                    yield Button("show", id="toggle-confirm-password", classes="auth-password-toggle")
                with Center(id="auth-buttons"):
                    yield Button("Sign in", id="submit", variant="primary")
                yield Static(
                    "New here? [b]Tab[/b] to create an account instead", id="auth-toggle"
                )

    def on_mount(self) -> None:
        self._sync_mode()
        self.query_one("#username", Input).focus()

    def _sync_mode(self) -> None:
        """Shows/hides the email/confirm-password fields and relabels the
        screen for the current mode, without tearing down and rebuilding the
        widget tree."""
        email = self.query_one("#email", Input)
        confirm_row = self.query_one("#confirm-row")
        title = self.query_one("#auth-subtitle", Static)
        toggle = self.query_one("#auth-toggle", Static)
        submit = self.query_one("#submit", Button)

        if self._mode == "sign_in":
            email.display = False
            confirm_row.display = False
            title.update("Sign in to continue")
            submit.label = "Sign in"
            toggle.update("New here? [b]Tab[/b] to create an account instead")
        else:
            email.display = True
            confirm_row.display = True
            title.update("Create your account")
            submit.label = "Sign up"
            toggle.update("Already have an account? [b]Tab[/b] to sign in instead")

    def action_toggle_mode(self) -> None:
        self._mode = "sign_up" if self._mode == "sign_in" else "sign_in"
        self._clear_error()
        self._sync_mode()

    def on_key(self, event) -> None:
        if event.key == "tab":
            event.stop()
            event.prevent_default()
            self.action_toggle_mode()

    def _clear_error(self) -> None:
        error = self.query_one("#auth-error", Static)
        error.remove_class("visible")
        error.update("")

    def _show_error(self, message: str) -> None:
        error = self.query_one("#auth-error", Static)
        error.update(message)
        error.add_class("visible")

    def on_input_submitted(self, message: Input.Submitted) -> None:
        # Without stopping propagation, this bubbles past AuthScreen (a plain
        # Screen, not a ModalScreen) to CodeagentApp's own on_input_submitted
        # underneath, which would log the just-typed password to the
        # transcript as a "you:" line.
        message.stop()
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "submit":
            self._submit()
        elif event.button.id == "toggle-password":
            self._toggle_password_visibility("password")
        elif event.button.id == "toggle-confirm-password":
            self._toggle_password_visibility("confirm_password")

    def _toggle_password_visibility(self, input_id: str) -> None:
        field = self.query_one(f"#{input_id}", Input)
        field.password = not field.password
        toggle_id = "toggle-password" if input_id == "password" else "toggle-confirm-password"
        button = self.query_one(f"#{toggle_id}", Button)
        button.label = "hide" if not field.password else "show"

    def _submit(self) -> None:
        username = self.query_one("#username", Input).value.strip()
        password = self.query_one("#password", Input).value

        if not username or not password:
            self._show_error("Username and password are required.")
            return

        if self._mode == "sign_up":
            email = self.query_one("#email", Input).value.strip()
            confirm_password = self.query_one("#confirm_password", Input).value
            if not email:
                self._show_error("Email is required.")
                return
            if password != confirm_password:
                self._show_error("Passwords do not match.")
                return
            self._run_sign_up(username, email, password)
        else:
            self._run_sign_in(username, password)

    def _set_busy(self, busy: bool) -> None:
        for widget_id in ("username", "email", "password", "confirm_password"):
            self.query_one(f"#{widget_id}", Input).disabled = busy
        self.query_one("#submit", Button).disabled = busy

    @work(thread=True, exclusive=True)
    def _run_sign_up(self, username: str, email: str, password: str) -> None:
        self.app.call_from_thread(self._clear_error)
        self.app.call_from_thread(self._set_busy, True)
        try:
            ensure_api_server_running()
            sign_up(username, email, password)
            session = sign_in(username, password)
        except AuthError as exc:
            self.app.call_from_thread(self._show_error, str(exc))
        else:
            self.app.call_from_thread(self.dismiss, session)
        finally:
            self.app.call_from_thread(self._set_busy, False)

    @work(thread=True, exclusive=True)
    def _run_sign_in(self, username: str, password: str) -> None:
        self.app.call_from_thread(self._clear_error)
        self.app.call_from_thread(self._set_busy, True)
        try:
            ensure_api_server_running()
            session = sign_in(username, password)
        except AuthError as exc:
            self.app.call_from_thread(self._show_error, str(exc))
        else:
            self.app.call_from_thread(self.dismiss, session)
        finally:
            self.app.call_from_thread(self._set_busy, False)
