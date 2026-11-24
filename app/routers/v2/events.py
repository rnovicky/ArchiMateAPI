"""v2: MU-14 (3.17.0), change events as server-sent events (app/services/events.py)."""

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from app.auth import Principal, Role, authorize
from app.config import settings
from app.services import events

router = APIRouter(tags=["Events"], dependencies=[Depends(authorize)])


@router.get(
    "/events",
    summary="Change events: what changes in the models, as it happens (server-sent events)",
    description=(
        "A `text/event-stream` that stays open. First `ready` (its id: the last change so far), then a `change` "
        "event per transaction: the model, its revision, the first change (op, kind, item, name), `count`, and "
        "with several changes the first 20 as `changes`; user, client and request id for the role editor, as in "
        "`…/history`. With `model`, only the changes of those models, and every change of a model as a whole "
        "(created, renamed, imported, replaced, unlinked, deleted). A comment line keeps a quiet stream open. "
        "Resuming: `Last-Event-ID` (or `after`) gives what came since that event; when that cannot be told, "
        "one `reset` event: load again. 503 with Retry-After when too many streams are open; 404 when the "
        "server has events off (EVENTS=false). Since 3.17.0."
    ),
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def change_events(
    model: list[int] | None = Query(None, description="Only the changes of these models (repeatable)"),
    after: int | None = Query(None, ge=0, description="Resume after this event id (as Last-Event-ID)"),
    last_event_id: str | None = Header(None, alias="Last-Event-ID", include_in_schema=False),
    principal: Principal = Depends(authorize),
) -> StreamingResponse:
    if not settings.events:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Change events are turned off on this server (EVENTS=false).")
    if after is None and last_event_id and last_event_id.strip().isdigit():
        after = int(last_event_id.strip())
    who = (principal.name, principal.key_label)
    try:
        events.hub.admit(who)
    except events.TooManyStreams as e:
        exc = HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e), headers={"Retry-After": "60"})
        raise exc from e
    listener = events.Listener(who, frozenset(model or ()), full=principal.role >= Role.editor)
    return StreamingResponse(
        events.stream(listener, after), media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
