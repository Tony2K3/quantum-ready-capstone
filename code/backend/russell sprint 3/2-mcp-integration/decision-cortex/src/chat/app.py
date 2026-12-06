from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .auth import get_authenticator
from .llm import LLMError, get_provider
from .sessions import SessionError, SessionService
from .storage import get_store
from .tools import get_toolbox

# Auth first: a refused configuration (e.g. no JWT secret in production) must
# stop the process before the database pool or tool loop start threads that
# would keep it alive.
auth = get_authenticator()
store = get_store()
service = SessionService(store, get_provider(), get_toolbox())


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield
    store.close()


app = FastAPI(title="QuantumReady Assistant", lifespan=lifespan)


class CreateSession(BaseModel):
    title: str | None = None
    metadata: dict | None = None


class UpdateSession(BaseModel):
    title: str


class SendMessage(BaseModel):
    content: str


def bearer_token(authorization: str | None = Header(None)) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def current_user(token: str | None = Depends(bearer_token)) -> str:
    """The signed-in user's id (from apps/api, see auth.py); every session route is scoped to it."""
    return auth.authenticate(token)


@app.exception_handler(SessionError)
def session_error(_: Request, exc: SessionError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status_code)


@app.exception_handler(LLMError)
def llm_error(_: Request, exc: LLMError):
    return JSONResponse({"detail": str(exc)}, status_code=502)


@app.get("/health")
def health():
    return {"status": "ok", "service": "quantinnel-decision-cortex"}


# --- sessions ---------------------------------------------------------------

@app.post("/api/sessions", status_code=201)
def create_session(body: CreateSession, user: str = Depends(current_user)):
    return service.create(user, body.title, body.metadata)


@app.get("/api/sessions")
def list_sessions(status: str | None = None, user: str = Depends(current_user)):
    return service.list_all(user, status)


@app.get("/api/sessions/{sid}")
def get_session(sid: str, user: str = Depends(current_user)):
    return {**service.get(user, sid), "messages": service.history(user, sid)}


@app.patch("/api/sessions/{sid}")
def rename_session(sid: str, body: UpdateSession, user: str = Depends(current_user)):
    return service.rename(user, sid, body.title)


@app.post("/api/sessions/{sid}/close")
def close_session(sid: str, user: str = Depends(current_user)):
    return service.close(user, sid)


@app.post("/api/sessions/{sid}/reopen")
def reopen_session(sid: str, user: str = Depends(current_user)):
    return service.reopen(user, sid)


@app.delete("/api/sessions/{sid}", status_code=204)
def delete_session(sid: str, user: str = Depends(current_user)):
    service.delete(user, sid)


@app.post("/api/sessions/{sid}/messages")
def send_message(sid: str, body: SendMessage, user: str = Depends(current_user)):
    return service.send(user, sid, body.content)
