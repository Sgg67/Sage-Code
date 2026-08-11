# import necessary dependencies
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import StaticPool, create_engine
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from database.database import Base
from main_endpoints import app
from models.models import Users

# set a url for the test database
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"

# create the connection to the agent
engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

# set the testing session and bind the table 
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base.metadata.create_all(bind=engine)


# override the get db method to work with the new test database
def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


# override the get current user method to work with the test user
def override_get_current_user():
    return {"username": "sageman", "id": 1, "user_role": "admin"}

# test the client app
client = TestClient(app)

# set up a test fixture that will be used in all my tests
@pytest.fixture
def test_user():
    user = Users(
        username="sageman",
        email = "sageyanoff@gmail.com",
        firebase_uid="test-firebase-uid-123",
    )
    # test the connection to the db
    db = TestingSessionLocal()
    # add test user to db
    db.add(user)
    # commit change to db
    db.commit()
    # return user as it appears, because it is better for memory
    yield user
    # Tear down every table touched by a test, not just users -- the engine
    # is a single shared in-memory SQLite instance across the whole test
    # run, so leftover sessions/messages from one test would otherwise leak
    # into the next test's queries (e.g. "list only my own sessions" tests).
    with engine.connect() as connection:
        connection.execute(text("DELETE FROM messages;"))
        connection.execute(text("DELETE FROM sessions;"))
        connection.execute(text("DELETE FROM users;"))
        connection.commit()
