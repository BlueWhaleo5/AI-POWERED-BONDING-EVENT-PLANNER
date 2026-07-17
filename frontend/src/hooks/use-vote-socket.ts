"use client";

import { useEffect, useRef, useState } from "react";
import { useToast } from "./use-toast";

const WS_URL = process.env.NEXT_PUBLIC_WS_URL || "http://localhost:8000";
const WS_PATH = "/ws/socket.io";
const MAX_NOTIFICATIONS = 50;

export interface VoteNotification {
  id: string;
  notification_type: string;
  message: string;
  meta_data: any;
  created_at: string;
}

export function useVoteSocket(token: string | string[] | null, currentUser?: string) {
  // useParams() can return string | string[] — normalize to a single string
  const resolvedToken = Array.isArray(token) ? token[0] : token;
  const [connected, setConnected] = useState(false);
  const [realtimeNotifications, setRealtimeNotifications] = useState<VoteNotification[]>([]);
  const socketRef = useRef<any>(null);
  const currentUserRef = useRef(currentUser);
  const { toast } = useToast();

  useEffect(() => {
    currentUserRef.current = currentUser;
  }, [currentUser]);

  useEffect(() => {
    if (!resolvedToken) return;

    let mounted = true;

    async function connect() {
      const { io } = await import("socket.io-client");
      if (!mounted) return;

      const socket = io(WS_URL, {
        path: WS_PATH,
        transports: ["websocket"],
      });

      socketRef.current = socket;

      socket.on("connect", () => {
        setConnected(true);
        socket.emit("join_vote_session", { token: resolvedToken });
      });

      socket.on("disconnect", () => {
        setConnected(false);
      });
      
      const handleNotification = (data: any, type: string) => {
        if (data && data.notification && data.notification.message) {
            // Don't toast if it's the current user's own action
            // meta_data is now nested inside the notification object
            const authorName = data.notification.meta_data?.author_name;
            if (currentUserRef.current && authorName === currentUserRef.current) {
                return;
            }
            
            toast({
                title: "Có cập nhật mới",
                description: data.notification.message
            });

            const newNotif: VoteNotification = {
                id: crypto.randomUUID(),
                notification_type: type,
                message: data.notification.message,
                meta_data: data.notification.meta_data || {},
                created_at: data.notification.created_at || new Date().toISOString()
            };
            setRealtimeNotifications(prev => [newNotif, ...prev].slice(0, MAX_NOTIFICATIONS));
        }
      }

      socket.on("new_suggestion", (data: any) => {
        handleNotification(data, "new_suggestion");
      });

      socket.on("suggestion_voted", (data: any) => {
        handleNotification(data, "new_vote");
      });

      socket.on("new_comment", (data: any) => {
        handleNotification(data, "new_comment");
      });
    }

    connect();

    return () => {
      mounted = false;
      if (socketRef.current) {
        socketRef.current.emit("leave_vote_session", { token: resolvedToken });
        socketRef.current.disconnect();
      }
    };
  }, [resolvedToken, toast]);

  return {
    connected,
    socket: socketRef.current,
    realtimeNotifications
  };
}
