# Import all necessary dependencies
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload
from database.database import SessionLocal
from models.models import Sessions as SessionModel, Messages as MessageModel
from starlette import status
from .auth import get_current_user


# call the api router
router = APIRouter(
    prefix="/sessions",
    tags=['sessions']
)

# grab the db and then close it
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# get the user and database dependencies
db_dependency = Annotated[Session, Depends(get_db)]
user_dependency = Annotated[dict, Depends(get_current_user)]


# Initialize model for creating sessions
class SessionCreate(BaseModel):
    title: str = "New chat"

# Initialize model for adding a message to a session (short-term memory entry)
class MessageCreate(BaseModel):
    role: str
    content: str


# fetch a session owned by the current user, or raise 404 if missing/not theirs
def _get_owned_session(db: Session, session_id: int, user_id: int) -> SessionModel:
    session = db.query(SessionModel).filter(SessionModel.id == session_id).first()
    if not session or session.user != user_id:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


### Endpoints ###
# 1. GET ALL SESSIONS (history list, most recent first)
@router.get("/", status_code=status.HTTP_200_OK)
async def get_all_sessions(db: db_dependency, user: user_dependency):
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication Failed")

    return (
        db.query(SessionModel)
        .filter(SessionModel.user == user.get("id"))
        .order_by(SessionModel.created_at.desc())
        .all()
    )


# 2. GET A SINGLE SESSION WITH ITS MESSAGE HISTORY (short-term memory replay)
@router.get("/{session_id}", status_code=status.HTTP_200_OK)
async def get_session(session_id: int, db: db_dependency, user: user_dependency):
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication Failed")

    session = (
        db.query(SessionModel)
        .options(joinedload(SessionModel.messages))
        .filter(SessionModel.id == session_id)
        .first()
    )
    if not session or session.user != user.get("id"):
        raise HTTPException(status_code=404, detail="Session not found")

    return session


# 3. CREATE A SESSION
@router.post("/create-session", status_code=status.HTTP_201_CREATED)
async def create_session(user: user_dependency, db: db_dependency, session_data: SessionCreate):
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication Failed")

    new_session = SessionModel(
        user=user.get("id"),
        title=session_data.title,
    )

    db.add(new_session)
    db.commit()
    db.refresh(new_session)
    return new_session


# 4. DELETE A SESSION
@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(session_id: int, user: user_dependency, db: db_dependency):
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication Failed")

    session = _get_owned_session(db, session_id, user.get("id"))

    db.delete(session)
    db.commit()


# 5. ADD A MESSAGE TO A SESSION (records short-term memory / chat history)
@router.post("/{session_id}/messages", status_code=status.HTTP_201_CREATED)
async def add_message(
    session_id: int, user: user_dependency, db: db_dependency, message_data: MessageCreate
):
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication Failed")

    _get_owned_session(db, session_id, user.get("id"))

    new_message = MessageModel(
        session_id=session_id,
        role=message_data.role,
        content=message_data.content,
    )

    db.add(new_message)
    db.commit()
    db.refresh(new_message)
    return new_message


# 6. GET ALL MESSAGES FOR A SESSION
@router.get("/{session_id}/messages", status_code=status.HTTP_200_OK)
async def get_messages(session_id: int, user: user_dependency, db: db_dependency):
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication Failed")

    session = _get_owned_session(db, session_id, user.get("id"))
    return session.messages
