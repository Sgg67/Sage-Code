# import necessary dependencies
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from tests.utils import TestingSessionLocal, test_user
import routers.auth as auth_router
import firebase_auth
from routers.auth import get_current_user

# get_current_user checks the Authorization header/bearer token first and
# only falls back to request.cookies if that's empty -- a bare Request with
# no ASGI scope has no .cookies to read, so pass the token as a bearer
# header instead of relying on the (unused, since a token is always given
# in these tests) cookie fallback.
def _request_with_bearer_token(token: str) -> Request:
    scope = {
        "type": "http",
        "headers": [(b"authorization", f"Bearer {token}".encode())],
    }
    return Request(scope)


# a valid Firebase token resolves to the matching local Users row
@pytest.mark.asyncio
async def test_get_current_user_valid_token(test_user):
    db = TestingSessionLocal()
    request = _request_with_bearer_token("fake-id-token")

    with patch.object(
        auth_router,
        "verify_id_token",
        return_value={"uid": test_user.firebase_uid, "email": test_user.email},
    ):
        user = await get_current_user(request, token="fake-id-token", db=db)

    assert user == {"username": "sageman", "id": test_user.id, "user_role": "user"}


# an invalid/expired Firebase token is rejected with a 401
@pytest.mark.asyncio
async def test_get_current_user_invalid_token():
    db = TestingSessionLocal()
    request = _request_with_bearer_token("bad-token")

    with patch.object(
        auth_router, "verify_id_token", side_effect=firebase_auth.FirebaseAuthError("bad token")
    ):
        with pytest.raises(HTTPException) as execinfo:
            await get_current_user(request, token="bad-token", db=db)

    assert execinfo.value.status_code == 401


# a valid Firebase token with no matching local Users row (e.g. local DB
# wiped independently of Firebase) must 401 cleanly, not crash
@pytest.mark.asyncio
async def test_get_current_user_no_matching_local_row():
    db = TestingSessionLocal()
    request = _request_with_bearer_token("orphan-token")

    with patch.object(
        auth_router, "verify_id_token", return_value={"uid": "no-such-uid", "email": "x@x.com"}
    ):
        with pytest.raises(HTTPException) as execinfo:
            await get_current_user(request, token="orphan-token", db=db)

    assert execinfo.value.status_code == 401


# no token at all is rejected with a 401
@pytest.mark.asyncio
async def test_get_current_user_missing_token():
    request = _request_with_bearer_token("")

    with pytest.raises(HTTPException) as execinfo:
        await get_current_user(request, token=None, db=None)

    assert execinfo.value.status_code == 401
    assert execinfo.value.detail == "Authentication token missing."
