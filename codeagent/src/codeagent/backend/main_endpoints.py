# import necessary dependencies
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from routers import auth, sessions

# start up the fast api endpoint
app = FastAPI()

# add middleware to the endpoints for proper access
# Only the local TUI (auth_client.py's API_BASE_URL) ever calls this API, so
# origins are pinned to localhost rather than "*" -- a wildcard origin
# combined with allow_credentials=True is invalid per the CORS spec (browsers
# refuse to honor it) and flagged by every security scanner.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Schema (users/sessions/messages tables) is owned by Alembic migrations
# (see codeagent/alembic/) -- run `alembic upgrade head` before starting the
# app instead of relying on create_all() here, which can't handle column
# changes on an existing Neon database.

@app.get("/healthy")
def health_check():
    return {'status': 'Healthy'}

# include the auth router
app.include_router(auth.router)

# include the session router
app.include_router(sessions.router)

