# Firebase Authentication helpers, isolated from FastAPI's routing/dependency
# machinery so they're independently importable/mockable by tests.
import os

import firebase_admin
import httpx
from dotenv import load_dotenv
from firebase_admin import auth as firebase_admin_auth
from firebase_admin import credentials

load_dotenv()

IDENTITY_TOOLKIT_SIGNIN_URL = (
    "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"
)


class FirebaseAuthError(Exception):
    """Base error for any Firebase auth failure -- callers only need to
    catch this, not Firebase's specific exception taxonomy."""


class FirebaseEmailExistsError(FirebaseAuthError):
    pass


class FirebaseSignInError(FirebaseAuthError):
    pass


def _ensure_initialized() -> None:
    """Initializes the firebase-admin SDK on first real use, not at module
    import time -- tests mock every Firebase call via patch.object and must
    be able to import this module without a real service-account file."""
    if firebase_admin._apps:
        return
    path = os.environ.get("FIREBASE_SERVICE_ACCOUNT_PATH")
    if not path or not os.path.isfile(path):
        raise FirebaseAuthError(
            "Firebase is not configured (FIREBASE_SERVICE_ACCOUNT_PATH missing "
            "or invalid)."
        )
    cred = credentials.Certificate(path)
    firebase_admin.initialize_app(cred)


def verify_id_token(token: str) -> dict:
    """Verifies a Firebase ID token and returns its decoded claims (uid, email, ...)."""
    _ensure_initialized()
    try:
        return firebase_admin_auth.verify_id_token(token)
    except firebase_admin_auth.InvalidIdTokenError as exc:
        raise FirebaseAuthError(str(exc)) from exc
    except firebase_admin_auth.ExpiredIdTokenError as exc:
        raise FirebaseAuthError(str(exc)) from exc
    except firebase_admin_auth.RevokedIdTokenError as exc:
        raise FirebaseAuthError(str(exc)) from exc
    except firebase_admin.exceptions.FirebaseError as exc:
        raise FirebaseAuthError(str(exc)) from exc


def create_firebase_user(email: str, password: str):
    """Creates a Firebase user via the admin SDK, returning the UserRecord (.uid, .email)."""
    _ensure_initialized()
    try:
        return firebase_admin_auth.create_user(email=email, password=password)
    except firebase_admin_auth.EmailAlreadyExistsError as exc:
        raise FirebaseEmailExistsError(str(exc)) from exc
    except firebase_admin.exceptions.FirebaseError as exc:
        raise FirebaseAuthError(str(exc)) from exc


def delete_firebase_user(uid: str) -> None:
    """Deletes a Firebase user -- used to roll back signup if the local
    Neon commit fails after the Firebase account was already created."""
    _ensure_initialized()
    try:
        firebase_admin_auth.delete_user(uid)
    except firebase_admin.exceptions.FirebaseError as exc:
        raise FirebaseAuthError(str(exc)) from exc


def _extract_firebase_error(resp: httpx.Response) -> str:
    try:
        return resp.json().get("error", {}).get("message", "UNKNOWN_ERROR")
    except ValueError:
        return "UNKNOWN_ERROR"


def sign_in_with_password(email: str, password: str) -> dict:
    """Calls the Identity Toolkit REST signInWithPassword endpoint (a plain
    REST call authenticated by the Web API key, not the admin SDK -- the
    admin SDK deliberately doesn't expose password verification)."""
    web_api_key = os.environ.get("FIREBASE_WEB_API_KEY")
    if not web_api_key:
        raise FirebaseAuthError("FIREBASE_WEB_API_KEY is not configured.")
    try:
        resp = httpx.post(
            IDENTITY_TOOLKIT_SIGNIN_URL,
            params={"key": web_api_key},
            json={"email": email, "password": password, "returnSecureToken": True},
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise FirebaseSignInError(f"Could not reach Firebase: {exc}") from exc
    if resp.status_code >= 400:
        raise FirebaseSignInError(_extract_firebase_error(resp))
    return resp.json()  # {"idToken", "localId", "email", "refreshToken", ...}
