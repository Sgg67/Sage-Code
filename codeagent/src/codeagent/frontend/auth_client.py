"""Thin httpx client for the FastAPI auth backend (backend/routers/auth.py),
plus a helper to boot that backend in-process so the TUI is a single command
to run -- the user shouldn't have to start uvicorn by hand in another shell.
"""

# import annotations
from __future__ import annotations

# import threading, time, and dataclasses
import threading
import time
from dataclasses import dataclass

# import httpx for http handling
import httpx

# set the api host, port, and url
API_HOST = "127.0.0.1"
API_PORT = 8000
API_BASE_URL = f"http://{API_HOST}:{API_PORT}"

# set a variable saying the server did not start
_server_started = False
# add a threading lock
_server_lock = threading.Lock()


# class that throws an authentication error
class AuthError(Exception):
    """Raised for any sign-up/sign-in failure, message is user-facing."""


# set a data class with access token and username
@dataclass
class Session:
    access_token: str
    token_type: str
    username: str

    # bearer-auth header used for every authenticated sessions/messages call
    def auth_header(self) -> dict:
        return {"Authorization": f"{self.token_type.capitalize()} {self.access_token}"}


# function to ensure that the api server is running
def ensure_api_server_running() -> None:
    """Starts the FastAPI auth backend on a background daemon thread the
    first time it's called; subsequent calls are no-ops. Safe to call from
    the Textual worker thread right before the first auth request."""
    # have a global variable, saying that the server started
    global _server_started
    # use a server lock
    with _server_lock:
        # if the server started return the server
        if _server_started:
            return
        from codeagent.backend.main import run_api

        # set up the thread
        thread = threading.Thread(
            target=run_api, kwargs={"host": API_HOST, "port": API_PORT}, daemon=True
        )
        # start the thread
        thread.start()
        # set the server started variable to true
        _server_started = True

    # call the wait util healthy function to ensure the server is healthy
    _wait_until_healthy()


# wait until healthy function, checks that you only interact with the server if it is healthy
def _wait_until_healthy(timeout: float = 15.0) -> None:
    # set the deadline of when to use the server until
    deadline = time.monotonic() + timeout
    # checks when to throw an exception
    last_error: Exception | None = None
    # while the time is less than the deadline
    while time.monotonic() < deadline:
        # try to call the http server
        try:
            # try to call a get request on the server
            resp = httpx.get(f"{API_BASE_URL}/healthy", timeout=1.0)
            # if the status code is 200
            if resp.status_code == 200:
                return
        # otherwise throw an exception signifying an error has occured
        except httpx.HTTPError as exc:
            last_error = exc
        # have the thread sleep
        time.sleep(0.25)
    # raise an authentication error
    raise AuthError(f"Auth server did not start in time: {last_error}")


# signup function that signs up the user
def sign_up(username: str, email: str, password: str) -> None:
    """Calls POST /auth/create_user. Raises AuthError with a user-facing
    message on any failure (duplicate username/email, validation, etc.)."""
    try:
        # try to succesfully signup the the user
        resp = httpx.post(
            f"{API_BASE_URL}/auth/create_user",
            json={"username": username, "email": email, "password": password},
            timeout=10.0,
        )
    # otherwise throw an exception signifying an authentication error
    except httpx.HTTPError as exc:
        raise AuthError(f"Could not reach the auth server: {exc}") from exc

    # if the response code is 400 or higher throw an error, as endpoint is not valid
    if resp.status_code >= 400:
        raise AuthError(_extract_detail(resp))


# function that signs in the user
def sign_in(username: str, password: str) -> Session:
    """Calls POST /auth/token (OAuth2 password flow) and returns a Session
    holding the JWT. Raises AuthError with a user-facing message on failure."""
    # try to sign in the user
    try:
        resp = httpx.post(
            f"{API_BASE_URL}/auth/token",
            data={"username": username, "password": password},
            timeout=10.0,
        )
    # otherwise throw an error saying that your unable to reach the server
    except httpx.HTTPError as exc:
        raise AuthError(f"Could not reach the auth server: {exc}") from exc
    # if the the response code is 400 or greater throw an auth error
    if resp.status_code >= 400:
        raise AuthError(_extract_detail(resp))

    # get the response body
    body = resp.json()
    # return the session
    return Session(
        access_token=body["access_token"], token_type=body["token_type"], username=username
    )

# extract detail from the response
def _extract_detail(resp: httpx.Response) -> str:
    # try to extract detail from the response
    try:
        detail = resp.json().get("detail")
    # otherwise throw a value error
    except ValueError:
        detail = None
    # if the error is in the form of string return the detail of the error
    if isinstance(detail, str):
        return detail
    return f"Request failed ({resp.status_code})"


# --- Chat sessions / history / short-term memory -------------------------

# a saved chat, listed in history
@dataclass
class ChatSession:
    id: int
    title: str


# a single message stored in a session (short-term memory replayed into the crew)
@dataclass
class ChatMessage:
    role: str
    content: str


# create a new chat session, returning its id/title
def create_session(session: Session, title: str = "New chat") -> ChatSession:
    try:
        resp = httpx.post(
            f"{API_BASE_URL}/sessions/create-session",
            json={"title": title},
            headers=session.auth_header(),
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise AuthError(f"Could not reach the auth server: {exc}") from exc
    if resp.status_code >= 400:
        raise AuthError(_extract_detail(resp))
    body = resp.json()
    return ChatSession(id=body["id"], title=body["title"])


# list all of the current user's chat sessions, most recent first (history)
def list_sessions(session: Session) -> list[ChatSession]:
    try:
        resp = httpx.get(
            f"{API_BASE_URL}/sessions/",
            headers=session.auth_header(),
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise AuthError(f"Could not reach the auth server: {exc}") from exc
    if resp.status_code >= 400:
        raise AuthError(_extract_detail(resp))
    return [ChatSession(id=item["id"], title=item["title"]) for item in resp.json()]


# delete a chat session (and its message history) from history
def delete_session(session: Session, session_id: int) -> None:
    try:
        resp = httpx.delete(
            f"{API_BASE_URL}/sessions/{session_id}",
            headers=session.auth_header(),
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise AuthError(f"Could not reach the auth server: {exc}") from exc
    if resp.status_code >= 400:
        raise AuthError(_extract_detail(resp))


# fetch a session's message history, in chronological order (short-term memory)
def get_session_messages(session: Session, session_id: int) -> list[ChatMessage]:
    try:
        resp = httpx.get(
            f"{API_BASE_URL}/sessions/{session_id}/messages",
            headers=session.auth_header(),
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise AuthError(f"Could not reach the auth server: {exc}") from exc
    if resp.status_code >= 400:
        raise AuthError(_extract_detail(resp))
    return [ChatMessage(role=item["role"], content=item["content"]) for item in resp.json()]


# append one message (user prompt or assistant reply) to a session's history
def add_message(session: Session, session_id: int, role: str, content: str) -> None:
    try:
        resp = httpx.post(
            f"{API_BASE_URL}/sessions/{session_id}/messages",
            json={"role": role, "content": content},
            headers=session.auth_header(),
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise AuthError(f"Could not reach the auth server: {exc}") from exc
    if resp.status_code >= 400:
        raise AuthError(_extract_detail(resp))
