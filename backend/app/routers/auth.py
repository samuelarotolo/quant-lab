import hmac

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from app.config import settings
from app.deps import make_session_token, require_auth

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    password: str


@router.post("/login")
def login(body: LoginRequest, response: Response) -> dict:
    if not hmac.compare_digest(body.password, settings.app_password):
        raise HTTPException(status_code=401, detail="wrong password")
    response.set_cookie(
        key=settings.session_cookie_name,
        value=make_session_token(),
        max_age=settings.session_max_age_s,
        httponly=True,
        samesite="lax",
    )
    return {"ok": True}


@router.post("/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(settings.session_cookie_name)
    return {"ok": True}


@router.get("/me", dependencies=[Depends(require_auth)])
def me() -> dict:
    return {"authenticated": True}
