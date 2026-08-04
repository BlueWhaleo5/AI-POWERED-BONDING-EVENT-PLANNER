"use client";

/**
 * useWorkspace — BondAI Collaborative Workspace Hook
 *
 * Manages Socket.IO connection for real-time collaborative editing.
 * Provides:
 *   - presence: list of active users in the workspace
 *   - lockedCells: map of cell_id → { user_id, color }
 *   - onCellChange: callback when another user changes a cell
 *   - emitCellChange: send a cell change to other users
 *   - emitCellLock / emitCellUnlock: optimistic lock for focused cell
 *   - emitCursorMove: tell others which section you're viewing
 *
 * Usage:
 *   const ws = useWorkspace({ workspaceId: proposalId, userId, userName });
 *   ws.emitCellChange("timeline.0.0.activity", "Ăn sáng");
 */

import { useEffect, useRef, useState, useCallback } from "react";
import { getWsToken } from "@/lib/api";

// Dynamic import so socket.io-client doesn't crash in SSR
async function getIO() {
  const { io } = await import("socket.io-client");
  return io;
}

const WS_URL = process.env.NEXT_PUBLIC_WS_URL || "http://localhost:8000";
const WS_PATH = "/ws/socket.io";

export interface WorkspaceUser {
  user_id: string;
  name: string;
  color: string;
  section: string | null;
}

export interface LockedCell {
  user_id: string;
  color: string;
}

export interface ProposalUpdatedEvent {
  updated_by_user_id: string;
  updated_by_name: string;
  updated_at: string;
}

export interface UseWorkspaceOptions {
  workspaceId: string | null;
  userId: string;
  userName: string;
  onCellChange?: (cellId: string, value: any, userId: string) => void;
  // Fired when someone else saves the proposal (see proposals.py:
  // update_proposal) — the page has no live field-level merge, so this is
  // the signal to show a "new changes available" prompt instead of the user
  // finding out only after their own overwrite-on-save.
  onProposalUpdated?: (event: ProposalUpdatedEvent) => void;
}

export function useWorkspace({ workspaceId, userId, userName, onCellChange, onProposalUpdated }: UseWorkspaceOptions) {
  const [connected, setConnected] = useState(false);
  const [presence, setPresence] = useState<WorkspaceUser[]>([]);
  const [lockedCells, setLockedCells] = useState<Record<string, LockedCell>>({});
  const socketRef = useRef<any>(null);

  // Callbacks are read via refs inside the socket handlers below so a new
  // render (new inline function identity) doesn't require tearing down and
  // reconnecting the socket — the connect effect intentionally only depends
  // on [workspaceId, userId, userName]. Without this, handlers captured the
  // very first render's callback forever (stale closure).
  const onCellChangeRef = useRef(onCellChange);
  useEffect(() => { onCellChangeRef.current = onCellChange; }, [onCellChange]);
  const onProposalUpdatedRef = useRef(onProposalUpdated);
  useEffect(() => { onProposalUpdatedRef.current = onProposalUpdated; }, [onProposalUpdated]);

  useEffect(() => {
    if (!workspaceId || !userId) return;

    let mounted = true;

    const connectSocket = async () => {
      try {
        // Fetch a short-lived token over the already-authenticated REST
        // session — the backend uses it to resolve who's actually connecting
        // instead of trusting the client-supplied userId below (see
        // ws/workspace.py: join_workspace rejects unauthorized workspace_ids).
        const [io, wsToken] = await Promise.all([getIO(), getWsToken()]);
        // The effect may have been cleaned up (fast navigation/unmount)
        // while the above was in flight — creating and assigning the socket
        // now would orphan a connection the cleanup below never runs for.
        if (!mounted) return;

        const socket = io(WS_URL, {
          path: WS_PATH,
          transports: ["websocket", "polling"],
          reconnectionAttempts: 5,
          reconnectionDelay: 2000,
          auth: wsToken ? { token: wsToken } : undefined,
        });

        socketRef.current = socket;

        socket.on("connect", () => {
          if (!mounted) return;
          setConnected(true);
          // Join the workspace room
          socket.emit("join_workspace", {
            workspace_id: workspaceId,
            user_id: userId,
            user_name: userName,
          });
        });

        socket.on("disconnect", () => {
          if (!mounted) return;
          setConnected(false);
          setPresence([]);
        });

        socket.on("presence_update", (data: any) => {
          if (!mounted) return;
          setPresence(data.users ?? []);
        });

        socket.on("cell_locked", (data: any) => {
          if (!mounted) return;
          setLockedCells(prev => ({
            ...prev,
            [data.cell_id]: { user_id: data.user_id, color: data.color },
          }));
        });

        socket.on("cell_unlocked", (data: any) => {
          if (!mounted) return;
          setLockedCells(prev => {
            const next = { ...prev };
            delete next[data.cell_id];
            return next;
          });
        });

        socket.on("cell_changed", (data: any) => {
          if (!mounted) return;
          onCellChangeRef.current?.(data.cell_id, data.value, data.user_id);
        });

        socket.on("proposal_updated", (data: any) => {
          if (!mounted) return;
          onProposalUpdatedRef.current?.({
            updated_by_user_id: data.updated_by_user_id,
            updated_by_name: data.updated_by_name,
            updated_at: data.updated_at,
          });
        });

      } catch (err) {
        console.warn("[useWorkspace] Socket.IO connection failed:", err);
      }
    };

    connectSocket();

    return () => {
      mounted = false;
      if (socketRef.current) {
        socketRef.current.emit("leave_workspace", {
          workspace_id: workspaceId,
          user_id: userId,
        });
        socketRef.current.disconnect();
        socketRef.current = null;
      }
      setConnected(false);
      setPresence([]);
    };
  }, [workspaceId, userId, userName]);

  const emitCellChange = useCallback((cellId: string, value: any) => {
    socketRef.current?.emit("cell_change", {
      workspace_id: workspaceId,
      cell_id: cellId,
      value,
      user_id: userId,
    });
  }, [workspaceId, userId]);

  const emitCellLock = useCallback((cellId: string) => {
    socketRef.current?.emit("cell_lock", {
      workspace_id: workspaceId,
      cell_id: cellId,
      user_id: userId,
    });
  }, [workspaceId, userId]);

  const emitCellUnlock = useCallback((cellId: string) => {
    socketRef.current?.emit("cell_unlock", {
      workspace_id: workspaceId,
      cell_id: cellId,
      user_id: userId,
    });
  }, [workspaceId, userId]);

  const emitCursorMove = useCallback((section: string) => {
    socketRef.current?.emit("cursor_move", {
      workspace_id: workspaceId,
      section,
      user_id: userId,
    });
  }, [workspaceId, userId]);

  return {
    connected,
    presence,
    lockedCells,
    emitCellChange,
    emitCellLock,
    emitCellUnlock,
    emitCursorMove,
  };
}
