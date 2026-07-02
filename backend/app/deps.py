from fastapi import Cookie, HTTPException
from itsdangerous import BadSignature, TimestampSigner

from app.config import settings

_signer = TimestampSigner(settings.secret_key)


def make_session_token() -> str:
    return _signer.sign(b"quantlab").decode()


def require_auth(
    quantlab_session: str | None = Cookie(default=None, alias=settings.session_cookie_name),
) -> None:
    if quantlab_session is None:
        raise HTTPException(status_code=401, detail="not authenticated")
    try:
        _signer.unsign(quantlab_session, max_age=settings.session_max_age_s)
    except BadSignature:
        raise HTTPException(status_code=401, detail="invalid session") from None
