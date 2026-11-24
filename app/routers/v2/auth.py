import datetime

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.auth import Principal, authenticate
from app.config import settings
from app.services.users import EXPIRY_WARNING_DAYS, now

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.get(
    "/me",
    summary="Describe the API key in use",
    description=(
        "Returns the name, role and permissions of the key that made the request. Any role may call it. "
        "Since 3.11.0 also where the key is (`source`: default, file or database) and, for a key of the "
        "database, its label, the user's display name, its expiry and `expiresSoon` (within 14 days). Since "
        "3.21.0 `requireIfMatch`: whether this API refuses (428) a change of an existing item that says no "
        "version (If-Match, or expectedVersion in the changes endpoint; REQUIRE_IF_MATCH)."
    ),
)
def me(principal: Principal = Depends(authenticate)) -> JSONResponse:
    expires = principal.expires_at
    return JSONResponse(
        {
            "name": principal.name,
            "role": principal.role.name,
            "permissions": principal.permissions,
            "source": principal.source,
            "keyLabel": principal.key_label,
            "displayName": principal.display_name,
            "expiresAt": expires.isoformat() + "Z" if expires else None,
            "expiresSoon": bool(expires and expires - now() <= datetime.timedelta(days=EXPIRY_WARNING_DAYS)),
            # 3.21.0: so that a client knows that every change of an existing item must say which version it read
            "requireIfMatch": settings.require_if_match,
        }
    )
