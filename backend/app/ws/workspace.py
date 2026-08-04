"""
WebSocket Workspace — BondAI Collaborative Editing
Uses python-socketio with Redis Pub/Sub for multi-instance broadcasting.

Rooms are named after workspace_id. Events:
  join_workspace(workspace_id, user_id, user_name)  → join room, broadcast presence
  leave_workspace(workspace_id, user_id)             → leave room, broadcast
  cell_lock(workspace_id, cell_id, user_id)          → lock cell (optimistic lock)
  cell_unlock(workspace_id, cell_id, user_id)        → release lock
  cell_change(workspace_id, cell_id, value, user_id) → broadcast edit
  cursor_move(workspace_id, section, user_id)         → presence cursor position

Architecture:
  FastAPI app (ASGI)
       ↕
  Socket.IO server (engineio + socketio)
       ↕
  Redis Pub/Sub (broadcast across multiple server instances)
"""
import logging
import uuid
import socketio
from jose import jwt, JWTError
from sqlalchemy import select
from app.core.config import get_settings
from app.core.security import ALGORITHM
from app.db.session import AsyncSessionLocal
from app.models.models import User, Proposal

logger = logging.getLogger(__name__)
settings = get_settings()


# ── Socket.IO Server ──────────────────────────────────────────────────────────

def create_sio_server() -> socketio.AsyncServer:
    """
    Create Socket.IO server with Redis Pub/Sub manager.
    Falls back to in-memory manager if Redis isn't reachable.
    """
    mgr = None
    try:
        # socketio.AsyncRedisManager only lazily constructs its client — it
        # never actually connects here, so a try/except around it alone can't
        # detect an unreachable Redis. Ping synchronously first so we truly
        # fall back to in-memory when Redis is down, instead of picking the
        # Redis manager and only failing later at emit/broadcast time.
        import redis as _sync_redis
        probe = _sync_redis.from_url(settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2)
        probe.ping()
        probe.close()

        mgr = socketio.AsyncRedisManager(settings.REDIS_URL)
        logger.info(f"Socket.IO using Redis manager: {settings.REDIS_URL}")
    except Exception as e:
        logger.warning(f"Redis unreachable ({e}), falling back to in-memory Socket.IO manager")
        mgr = None  # socketio will use default in-memory pubsub

    if mgr:
        sio = socketio.AsyncServer(
            async_mode="asgi",
            cors_allowed_origins="*",
            client_manager=mgr,
            logger=False,
            engineio_logger=False,
        )
    else:
        sio = socketio.AsyncServer(
            async_mode="asgi",
            cors_allowed_origins="*",
            logger=False,
            engineio_logger=False,
        )

    return sio


sio = create_sio_server()

# ASGI app to mount on FastAPI
socket_app = socketio.ASGIApp(sio, socketio_path="/ws/socket.io")


# ── In-memory presence store ──────────────────────────────────────────────────
# workspace_id → {user_id: {name, color, section, sids: set[sid]}}
# A user can hold multiple sockets (e.g. two browser tabs); presence for that
# user should only be cleared once every socket has disconnected/left.
_presence: dict[str, dict[str, dict]] = {}

# sid → {"id": user_id, "name": display_name}, populated at connect() from the
# short-lived token fetched via GET /auth/ws-token (see auth.py) — this is the
# only trusted source of identity for workspace events; client-supplied
# user_id/user_name in event payloads must never be trusted for anything
# access-control-relevant (a socket client can send arbitrary JSON).
_sid_identity: dict[str, dict] = {}

# sid → workspace_id the socket was authorized to join (set in
# on_join_workspace after the DB access check). Every subsequent workspace
# event is scoped to this value so a client can't send an arbitrary
# workspace_id it was never authorized for.
_sid_workspace: dict[str, str] = {}


async def _resolve_identity(token: str | None) -> dict | None:
    """Decode the short-lived WS token and look up the user. None if invalid/missing."""
    if not token:
        return None
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("sub")
    except JWTError:
        return None
    if not user_id:
        return None
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.id == user_id))
        user = result.scalar_one_or_none()
    if not user or user.is_banned:
        return None
    return {"id": str(user.id), "name": user.full_name or user.email}


async def _authorize_workspace(user_id: str, workspace_id: str) -> bool:
    """workspace_id is the Proposal id (see proposals.py: useWorkspace is keyed
    by proposalId, not a separate Workspace row). Only the creator or the
    designated co-editor may join — mirrors _require_editor in proposals.py."""
    try:
        proposal_uuid = uuid.UUID(workspace_id)
    except (ValueError, AttributeError, TypeError):
        return False
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Proposal).where(Proposal.id == proposal_uuid))
        proposal = result.scalar_one_or_none()
    if not proposal:
        return False
    return user_id in (str(proposal.created_by), str(proposal.co_editor_id))

# Assign a color to each user in the room for visual differentiation
_USER_COLORS = [
    "#10b981", "#3b82f6", "#f59e0b", "#ec4899",
    "#8b5cf6", "#06b6d4", "#84cc16", "#f97316",
]


def _get_user_color(workspace_id: str, user_id: str) -> str:
    users = list(_presence.get(workspace_id, {}).keys())
    if user_id in users:
        return _presence[workspace_id][user_id].get("color", _USER_COLORS[0])
    idx = len(users) % len(_USER_COLORS)
    return _USER_COLORS[idx]


# ── Event Handlers ────────────────────────────────────────────────────────────

@sio.event
async def connect(sid, environ, auth=None):
    """`auth` is the object the client passes to `io(url, { auth })` — here a
    short-lived token from GET /auth/ws-token. Anonymous connections are still
    allowed (needed for the public vote-session rooms below), just without a
    resolved identity, which on_join_workspace requires."""
    token = auth.get("token") if isinstance(auth, dict) else None
    identity = await _resolve_identity(token)
    if identity:
        _sid_identity[sid] = identity
    logger.debug(f"Socket.IO client connected: {sid} (authenticated={bool(identity)})")


@sio.event
async def disconnect(sid):
    """Clean up presence when client disconnects (only removing this socket)."""
    _sid_identity.pop(sid, None)
    _sid_workspace.pop(sid, None)
    for workspace_id, users in list(_presence.items()):
        for user_id, info in list(users.items()):
            sids = info.get("sids", set())
            if sid in sids:
                sids.discard(sid)
                if not sids:
                    del _presence[workspace_id][user_id]
                    await sio.emit(
                        "presence_update",
                        {"type": "leave", "user_id": user_id, "users": _get_users_list(workspace_id)},
                        room=workspace_id,
                    )
                    logger.debug(f"Cleaned presence for {user_id} in {workspace_id}")
    logger.debug(f"Socket.IO client disconnected: {sid}")


@sio.on("join_workspace")
async def on_join_workspace(sid, data):
    """
    data: { workspace_id }
    Client joins the workspace room and gets current presence. Identity comes
    from the authenticated connection (_sid_identity), never from `data` —
    a socket client can send arbitrary JSON, so user_id/user_name here would
    otherwise let anyone spoof another user's presence.
    """
    workspace_id = data.get("workspace_id")
    identity = _sid_identity.get(sid)

    if not workspace_id or not identity:
        return
    if not await _authorize_workspace(identity["id"], workspace_id):
        logger.warning(f"Rejected join_workspace: user {identity['id']} lacks access to proposal {workspace_id}")
        return

    user_id = identity["id"]
    user_name = identity["name"]
    _sid_workspace[sid] = workspace_id

    await sio.enter_room(sid, workspace_id)

    if workspace_id not in _presence:
        _presence[workspace_id] = {}

    existing = _presence[workspace_id].get(user_id)
    if existing:
        existing["sids"].add(sid)
        existing["name"] = user_name
        color = existing["color"]
    else:
        color = _get_user_color(workspace_id, user_id)
        _presence[workspace_id][user_id] = {
            "name": user_name,
            "color": color,
            "section": None,
            "sids": {sid},
        }

    # Notify all in room (including sender)
    await sio.emit(
        "presence_update",
        {
            "type": "join",
            "user_id": user_id,
            "user_name": user_name,
            "color": color,
            "users": _get_users_list(workspace_id),
        },
        room=workspace_id,
    )
    logger.info(f"User {user_id} joined workspace {workspace_id}")


def _verified_member(sid, data) -> str | None:
    """Return the caller's verified user_id iff `data.workspace_id` matches the
    workspace this sid was authorized into via on_join_workspace — otherwise
    None, meaning the event should be dropped."""
    workspace_id = data.get("workspace_id")
    identity = _sid_identity.get(sid)
    if not workspace_id or not identity or _sid_workspace.get(sid) != workspace_id:
        return None
    return identity["id"]


@sio.on("leave_workspace")
async def on_leave_workspace(sid, data):
    """data: { workspace_id }"""
    user_id = _verified_member(sid, data)
    if not user_id:
        return
    workspace_id = data.get("workspace_id")

    await sio.leave_room(sid, workspace_id)
    _sid_workspace.pop(sid, None)

    if workspace_id in _presence and user_id in _presence[workspace_id]:
        sids = _presence[workspace_id][user_id].get("sids", set())
        sids.discard(sid)
        if not sids:
            del _presence[workspace_id][user_id]

    await sio.emit(
        "presence_update",
        {"type": "leave", "user_id": user_id, "users": _get_users_list(workspace_id)},
        room=workspace_id,
    )


@sio.on("cell_lock")
async def on_cell_lock(sid, data):
    """
    Optimistic lock: notify others a cell is being edited.
    data: { workspace_id, cell_id }
    """
    user_id = _verified_member(sid, data)
    if not user_id:
        return
    workspace_id = data.get("workspace_id")
    await sio.emit(
        "cell_locked",
        {
            "cell_id": data.get("cell_id"),
            "user_id": user_id,
            "color": _presence.get(workspace_id, {}).get(user_id, {}).get("color", "#10b981"),
        },
        room=workspace_id,
        skip_sid=sid,
    )


@sio.on("cell_unlock")
async def on_cell_unlock(sid, data):
    """data: { workspace_id, cell_id }"""
    user_id = _verified_member(sid, data)
    if not user_id:
        return
    await sio.emit(
        "cell_unlocked",
        {"cell_id": data.get("cell_id"), "user_id": user_id},
        room=data.get("workspace_id"),
        skip_sid=sid,
    )


@sio.on("cell_change")
async def on_cell_change(sid, data):
    """
    Broadcast a cell value change to all other users in the room.
    data: { workspace_id, cell_id, value }
    Does NOT persist — frontend still does optimistic updates + auto-save.
    """
    user_id = _verified_member(sid, data)
    if not user_id:
        return
    workspace_id = data.get("workspace_id")
    await sio.emit(
        "cell_changed",
        {
            "cell_id": data.get("cell_id"),
            "value": data.get("value"),
            "user_id": user_id,
        },
        room=workspace_id,
        skip_sid=sid,  # Don't echo back to sender
    )


@sio.on("cursor_move")
async def on_cursor_move(sid, data):
    """
    Lightweight presence: user is looking at a section.
    data: { workspace_id, section }
    """
    user_id = _verified_member(sid, data)
    if not user_id:
        return
    workspace_id = data.get("workspace_id")
    section = data.get("section")

    if workspace_id in _presence and user_id in _presence[workspace_id]:
        _presence[workspace_id][user_id]["section"] = section

    await sio.emit(
        "cursor_moved",
        {"user_id": user_id, "section": section},
        room=workspace_id,
        skip_sid=sid,
    )


@sio.on("join_vote_session")
async def on_join_vote_session(sid, data):
    """
    data: { token }
    Client joins a public vote session room.
    """
    token = data.get("token")
    if token:
        await sio.enter_room(sid, token)
        logger.info(f"Client {sid} joined vote session {token}")


@sio.on("leave_vote_session")
async def on_leave_vote_session(sid, data):
    """
    data: { token }
    """
    token = data.get("token")
    if token:
        await sio.leave_room(sid, token)
        logger.info(f"Client {sid} left vote session {token}")


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_users_list(workspace_id: str) -> list[dict]:
    """Return list of active users for the presence panel."""
    return [
        {
            "user_id": uid,
            "name": info["name"],
            "color": info["color"],
            "section": info.get("section"),
        }
        for uid, info in _presence.get(workspace_id, {}).items()
    ]
