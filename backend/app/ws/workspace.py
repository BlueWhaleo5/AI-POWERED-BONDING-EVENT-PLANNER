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
import socketio
from app.core.config import get_settings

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
async def connect(sid, environ):
    logger.debug(f"Socket.IO client connected: {sid}")


@sio.event
async def disconnect(sid):
    """Clean up presence when client disconnects (only removing this socket)."""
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
    data: { workspace_id, user_id, user_name }
    Client joins the workspace room and gets current presence.
    """
    workspace_id = data.get("workspace_id")
    user_id = data.get("user_id")
    user_name = data.get("user_name", "Ẩn danh")

    if not workspace_id or not user_id:
        return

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


@sio.on("leave_workspace")
async def on_leave_workspace(sid, data):
    """data: { workspace_id, user_id }"""
    workspace_id = data.get("workspace_id")
    user_id = data.get("user_id")

    await sio.leave_room(sid, workspace_id)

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
    data: { workspace_id, cell_id, user_id }
    """
    workspace_id = data.get("workspace_id")
    await sio.emit(
        "cell_locked",
        {
            "cell_id": data.get("cell_id"),
            "user_id": data.get("user_id"),
            "color": _presence.get(workspace_id, {}).get(data.get("user_id"), {}).get("color", "#10b981"),
        },
        room=workspace_id,
        skip_sid=sid,
    )


@sio.on("cell_unlock")
async def on_cell_unlock(sid, data):
    """data: { workspace_id, cell_id, user_id }"""
    await sio.emit(
        "cell_unlocked",
        {"cell_id": data.get("cell_id"), "user_id": data.get("user_id")},
        room=data.get("workspace_id"),
        skip_sid=sid,
    )


@sio.on("cell_change")
async def on_cell_change(sid, data):
    """
    Broadcast a cell value change to all other users in the room.
    data: { workspace_id, cell_id, value, user_id }
    Does NOT persist — frontend still does optimistic updates + auto-save.
    """
    workspace_id = data.get("workspace_id")
    await sio.emit(
        "cell_changed",
        {
            "cell_id": data.get("cell_id"),
            "value": data.get("value"),
            "user_id": data.get("user_id"),
        },
        room=workspace_id,
        skip_sid=sid,  # Don't echo back to sender
    )


@sio.on("cursor_move")
async def on_cursor_move(sid, data):
    """
    Lightweight presence: user is looking at a section.
    data: { workspace_id, section, user_id }
    """
    workspace_id = data.get("workspace_id")
    user_id = data.get("user_id")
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
