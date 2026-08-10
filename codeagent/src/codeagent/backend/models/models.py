# import necessary modules
from database.database import Base
from sqlalchemy import Column, ForeignKey, Integer, String, Boolean, DateTime
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

# create a user table that has various information of the user
class Users(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True)
    username = Column(String, unique=True)
    # Bridges to Firebase Authentication's identity; nullable since accounts
    # created before the Firebase migration have no Firebase identity.
    firebase_uid = Column(String, unique=True, nullable=True, index=True)
    hashed_password = Column(String)
    is_active = Column(Boolean, default=True)
    role = Column(String, default="user")

# a chat session belonging to a user; holds the running history of a build/conversation
class Sessions(Base):
    # have the table name of a session
    __tablename__ = "sessions"
    # have the id of a session
    id = Column(Integer, primary_key=True, index=True)
    # have the id of the user
    user = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"))
    # title of the chat
    title = Column(String, default="New chat")
    # when the chat was created
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # ordered by created_at so replaying a session's short-term memory keeps chat order
    messages = relationship(
        "Messages", back_populates="session", cascade="all, delete-orphan", order_by="Messages.created_at"
    )

# a single chat message (user prompt or assistant reply) within a session,
# used both for history display and as short-term memory replayed into the crew
class Messages(Base):
    # name of the table
    __tablename__ = "messages"
    # message id
    id = Column(Integer, primary_key=True, index=True)
    # the id of the session
    session_id = Column(Integer, ForeignKey("sessions.id", ondelete="CASCADE"))
    # the role of the user or the assistant
    role = Column(String)  # "user" or "assistant"
    # the content of message
    content = Column(String)
    # when the message was created
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    # the relationship between sessions and messages
    session = relationship("Sessions", back_populates="messages")