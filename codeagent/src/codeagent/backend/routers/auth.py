# import necessary dependencies
from typing import Annotated
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from fastapi import Depends, FastAPI, APIRouter, HTTPException, Request
from pydantic import BaseModel
from models.models import Users
from starlette import status
from database.database import SessionLocal
from fastapi.security import OAuth2PasswordRequestForm, OAuth2PasswordBearer
from firebase_auth import (
    FirebaseAuthError,
    FirebaseEmailExistsError,
    FirebaseSignInError,
    create_firebase_user,
    delete_firebase_user,
    sign_in_with_password,
    verify_id_token,
)

# add auth to the router of the api endpoint
router = APIRouter(
    prefix='/auth',
    tags=['auth']
)

# use a bearer token that authenticates the password; auto_error=False so a
# missing header raises our own 401 with a clearer message below
oauth2_bearer = OAuth2PasswordBearer(tokenUrl='auth/token', auto_error=False)


# have a class that creates the user
class CreateUserRequest(BaseModel):
    username:str
    email: str
    password: str

# have a class that creates the token
class Token(BaseModel):
    access_token: str
    token_type: str

# get the db
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ebnsure db has necessary dependencies
db_dependency = Annotated[Session, Depends(get_db)]

### Endpoints ###

# function that gets the current user, verifying a Firebase ID token and
# resolving it to the local Neon Users row via firebase_uid
async def get_current_user(
    request: Request,
    token: Annotated[str, Depends(oauth2_bearer)] = None,
    db: db_dependency = None,
):
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Authentication token missing.'
        )

    try:
        decoded = verify_id_token(token)
    except FirebaseAuthError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Could not validate user.')

    firebase_uid = decoded.get('uid')
    if not firebase_uid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Could not validate user.')

    local_user = db.query(Users).filter(Users.firebase_uid == firebase_uid).first()
    if not local_user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail='Could not validate user.')

    return {'username': local_user.username, 'id': local_user.id, 'user_role': local_user.role}

# post endpoint that creates user
@router.post("/create_user", status_code=status.HTTP_201_CREATED)
async def create_user(db: db_dependency, create_user_request: CreateUserRequest):
    # require non-blank credentials instead of letting Firebase/the DB reject
    # a blank string with a confusing low-level error
    if not create_user_request.username.strip() or not create_user_request.password.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Username and password are required.',
        )
    if not create_user_request.email.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Email is required.',
        )

    # check for an existing username/email up front so we can say which one
    # collided, rather than letting the DB's unique constraint 500 out
    if db.query(Users).filter(Users.username == create_user_request.username).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='That username is already taken.',
        )
    if db.query(Users).filter(Users.email == create_user_request.email).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='An account with that email already exists.',
        )

    # create the account in Firebase first (source of truth for credentials)
    try:
        firebase_user = create_firebase_user(create_user_request.email, create_user_request.password)
    except FirebaseEmailExistsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='An account with that email already exists.',
        )
    except FirebaseAuthError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    # relevant information regarding local user creation
    create_user_model = Users(
        email = create_user_request.email,
        username = create_user_request.username,
        firebase_uid = firebase_user.uid,
        is_active=True,
        role="user",
    )
    # add the user to the db
    db.add(create_user_model)
    try:
        # commit the change to the db
        db.commit()
    except IntegrityError:
        # belt-and-suspenders against a race between the checks above and
        # this commit (two signups for the same username at once). Roll back
        # the Firebase-side account too, so it doesn't become an orphan and
        # so retrying signup with the same email doesn't hit a stale error.
        db.rollback()
        delete_firebase_user(firebase_user.uid)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail='That username or email is already registered.',
        )


@router.post("/token", response_model=Token)
# # login for access token function
async def login_for_access_token(form_data: Annotated[OAuth2PasswordRequestForm, Depends()], db: db_dependency):
    # require non-blank credentials instead of failing lookup/verification
    # with the same generic message as a wrong password
    if not form_data.username.strip() or not form_data.password.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Username and password are required.',
        )

    # Firebase only knows accounts by email, but the app's login UX is
    # username-based -- resolve username -> email locally first.
    local_user = db.query(Users).filter(Users.username == form_data.username).first()
    if not local_user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Incorrect username or password.',
        )

    try:
        firebase_result = sign_in_with_password(local_user.email, form_data.password)
    except FirebaseSignInError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail='Incorrect username or password.',
        )

    # Backfill firebase_uid if this local row doesn't have it paired yet.
    if local_user.firebase_uid != firebase_result["localId"]:
        local_user.firebase_uid = firebase_result["localId"]
        db.commit()

    # return the bearer token (Firebase's ID token)
    # "bearer" here is the fixed OAuth2 token_type value, not a credential.
    return {
        "access_token": firebase_result["idToken"],
        "token_type": "bearer"  # nosec B105
    }
