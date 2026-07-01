"use client";

import { useEffect, useState, useRef } from "react";
import { Bell } from "lucide-react";
import { Button } from "@/components/ui/button";
import { VoteNotification } from "@/hooks/use-vote-socket";
import { API_BASE_URL } from "@/lib/api";

interface VoteNotificationBellProps {
  token: string;
  realtimeNotifications: VoteNotification[];
}

export function VoteNotificationBell({ token, realtimeNotifications }: VoteNotificationBellProps) {
  const [open, setOpen] = useState(false);
  const [dbNotifications, setDbNotifications] = useState<VoteNotification[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  // Track how many realtime notifications we've already counted as "read"
  const lastSeenCountRef = useRef(0);

  useEffect(() => {
    // Fetch historical notifications from DB
    fetch(`${API_BASE_URL}/proposals/public/${token}/notifications`)
      .then(res => res.json())
      .then((data: VoteNotification[]) => {
        if (Array.isArray(data)) {
           setDbNotifications(data);
        }
      })
      .catch(err => console.error("Failed to load notifications", err));
  }, [token]);

  useEffect(() => {
    // Increment unread count only for NEW notifications since last seen
    const newCount = realtimeNotifications.length - lastSeenCountRef.current;
    if (newCount > 0 && !open) {
      setUnreadCount(prev => prev + newCount);
    }
    lastSeenCountRef.current = realtimeNotifications.length;
  }, [realtimeNotifications, open]);

  const merged = [...realtimeNotifications, ...dbNotifications];

  const handleOpen = () => {
    setOpen(!open);
    if (!open) setUnreadCount(0); // clear unread count when opening
  };

  return (
    <div className="relative">
      <Button variant="outline" size="icon" onClick={handleOpen} className="relative rounded-full border-gray-200">
        <Bell className="w-5 h-5 text-gray-700" />
        {unreadCount > 0 && (
          <span className="absolute -top-1 -right-1 flex items-center justify-center w-5 h-5 text-[10px] font-bold text-white bg-red-500 rounded-full ring-2 ring-white">
            {unreadCount > 9 ? '9+' : unreadCount}
          </span>
        )}
      </Button>

      {open && (
        <div className="absolute right-0 z-50 w-80 mt-2 bg-white border border-gray-200 rounded-xl shadow-xl overflow-hidden animate-in fade-in zoom-in-95 duration-200 origin-top-right">
          <div className="px-4 py-3 bg-gray-50/80 border-b border-gray-100 font-semibold text-gray-800 flex justify-between items-center">
            <span>Thông báo</span>
            <span className="text-xs font-normal text-gray-500 bg-gray-200 px-2 py-0.5 rounded-full">{merged.length}</span>
          </div>
          <div className="max-h-96 overflow-y-auto">
            {merged.length === 0 ? (
              <div className="px-4 py-8 text-center text-sm text-gray-500 flex flex-col items-center">
                <Bell className="w-8 h-8 text-gray-300 mb-2" />
                <p>Không có thông báo nào.</p>
              </div>
            ) : (
              merged.map((n, idx) => (
                <div key={n.id || idx} className="px-4 py-3 border-b border-gray-50 hover:bg-blue-50/50 transition-colors">
                  <p className="text-sm text-gray-800 leading-snug">{n.message}</p>
                  <p className="text-[11px] text-gray-400 mt-1.5 font-medium">
                    {new Date(n.created_at).toLocaleString('vi-VN')}
                  </p>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
