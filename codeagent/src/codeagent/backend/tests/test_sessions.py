# Import all necessary dependencies
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from tests.utils import override_get_db
from sqlalchemy.orm import Session, joinedload
from database.database import SessionLocal
from models.models import Sessions as SessionModel, Messages as MessageModel
from starlette import status
from routers.sessions import _get_owned_session, get_all_sessions, get_current_user, get_messages, get_session, get_db
from utils import *

# ovveride the db just to work for testing
app.dependency_overrides[get_db] = override_get_db
def test_get_get_owned_session(test_user):
    db = TestingSessionLocal()
    get_curr_session = _get_owned_session(db, db.get("id"), test_user.get("id"))
    assert get_curr_session.session == db.get("id")

def test_invalid_session(test_user):
    db = TestingSessionLocal()
    get_curr_session = _get_owned_session(db, db.get("id"), test_user.get("id"))
    assert get_curr_session.status_code == 404