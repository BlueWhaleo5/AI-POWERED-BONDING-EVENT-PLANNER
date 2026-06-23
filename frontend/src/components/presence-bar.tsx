"use client";

/**
 * PresenceBar — hiển thị danh sách user đang cùng chỉnh sửa workspace
 * Hiển thị avatar màu sắc + tên + section đang xem.
 * Kết nối với useWorkspace hook.
 */

import { Wifi, WifiOff } from "lucide-react";
import type { WorkspaceUser } from "@/hooks/use-workspace";

interface PresenceBarProps {
  connected: boolean;
  presence: WorkspaceUser[];
  currentUserId: string;
}

export function PresenceBar({ connected, presence, currentUserId }: PresenceBarProps) {
  const others = presence.filter(u => u.user_id !== currentUserId);

  return (
    <div className="flex items-center gap-3">
      {/* Connection indicator */}
      <div
        title={connected ? "Đang kết nối realtime" : "Đang kết nối..."}
        className={`flex items-center gap-1.5 text-xs font-medium px-2.5 py-1 rounded-full transition-all ${
          connected
            ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
            : "bg-slate-100 text-slate-400 border border-slate-200 animate-pulse"
        }`}
      >
        {connected
          ? <Wifi className="h-3 w-3" />
          : <WifiOff className="h-3 w-3" />
        }
        {connected ? "Live" : "Đang kết nối"}
      </div>

      {/* Other users */}
      {others.length > 0 && (
        <div className="flex items-center gap-1">
          {others.slice(0, 5).map(user => (
            <div
              key={user.user_id}
              title={`${user.name}${user.section ? ` · ${user.section}` : ""}`}
              className="relative group"
            >
              {/* Avatar bubble */}
              <div
                className="w-7 h-7 rounded-full flex items-center justify-center text-white text-xs font-bold border-2 border-white shadow-sm cursor-default select-none"
                style={{ backgroundColor: user.color }}
              >
                {user.name.charAt(0).toUpperCase()}
              </div>

              {/* Tooltip */}
              <div className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 hidden group-hover:block z-50">
                <div className="bg-slate-900 text-white text-xs rounded-lg px-2.5 py-1.5 whitespace-nowrap shadow-xl">
                  <div className="font-semibold">{user.name}</div>
                  {user.section && (
                    <div className="opacity-70 text-[10px]">đang xem: {user.section}</div>
                  )}
                  {/* Arrow */}
                  <div className="absolute top-full left-1/2 -translate-x-1/2 border-4 border-transparent border-t-slate-900" />
                </div>
              </div>
            </div>
          ))}

          {others.length > 5 && (
            <div className="w-7 h-7 rounded-full bg-slate-200 flex items-center justify-center text-xs font-bold text-slate-600 border-2 border-white shadow-sm">
              +{others.length - 5}
            </div>
          )}

          <span className="text-xs text-slate-500 ml-1">
            {others.length === 1
              ? `${others[0].name} cũng đang xem`
              : `${others.length} người đang xem`
            }
          </span>
        </div>
      )}
    </div>
  );
}
