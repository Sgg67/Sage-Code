# import necessary modules
import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.declarative import declarative_base

load_dotenv()

# connect to postgres -- the connection string (with embedded credentials)
# lives in .env as DATABASE_URL, never hardcoded here
SQLALCHEMY_DATBASE_URL = os.environ["DATABASE_URL"]

# Create a sql alchemy engine. Connection failures from create_engine/connect
# can otherwise surface SQLAlchemy errors that embed the raw DSN (including
# the plaintext password) in their message -- re-raise with the password
# stripped so it never reaches the terminal/logs.
try:
    engine = create_engine(SQLALCHEMY_DATBASE_URL)
except SQLAlchemyError as exc:
    safe_url = make_url(SQLALCHEMY_DATBASE_URL).render_as_string(hide_password=True)
    raise SQLAlchemyError(f"Could not create database engine for {safe_url}") from None

# Create an instance of session local
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# initialize a base that will control db
Base = declarative_base()

