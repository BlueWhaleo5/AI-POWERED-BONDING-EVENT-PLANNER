"use client";

import { useCallback, useEffect, useState } from "react";

type Toast = {
  id: string;
  title?: string;
  description?: string;
  variant?: "default" | "destructive";
};

// Global toast store using a simple event emitter pattern
type ToastListener = (toasts: Toast[]) => void;
const listeners: Set<ToastListener> = new Set();
let toastQueue: Toast[] = [];

function notifyListeners() {
  listeners.forEach((l) => l([...toastQueue]));
}

function addToast(toast: Omit<Toast, "id">) {
  const id = Math.random().toString(36).slice(2);
  toastQueue = [{ id, ...toast }, ...toastQueue].slice(0, 5); // max 5 toasts
  notifyListeners();
  // Auto-remove after 4 seconds
  setTimeout(() => {
    toastQueue = toastQueue.filter((t) => t.id !== id);
    notifyListeners();
  }, 4000);
}

export function useToast() {
  const toast = useCallback(
    ({
      title,
      description,
      variant,
    }: {
      title?: string;
      description?: string;
      variant?: "default" | "destructive";
    }) => {
      addToast({ title, description, variant });
    },
    []
  );

  return { toast };
}

// ─── Toaster Component ───────────────────────────────────────────────────────

export function Toaster() {
  const [toasts, setToasts] = useState<Toast[]>([]);

  useEffect(() => {
    const listener: ToastListener = (t) => setToasts(t);
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  }, []);

  if (toasts.length === 0) return null;

  return (
    <div
      className="fixed bottom-4 right-4 z-[9999] flex flex-col gap-2 max-w-sm"
      aria-live="polite"
    >
      {toasts.map((t) => (
        <div
          key={t.id}
          className={`rounded-xl px-4 py-3 shadow-lg border text-sm flex items-start gap-3 animate-slide-in-right
            ${
              t.variant === "destructive"
                ? "bg-red-600 text-white border-red-700"
                : "bg-white text-gray-900 border-gray-200"
            }`}
          style={{
            animation: "slideInRight 0.25s ease-out forwards",
          }}
        >
          <div className="flex-1 min-w-0">
            {t.title && <p className="font-semibold leading-tight">{t.title}</p>}
            {t.description && (
              <p className={`mt-0.5 leading-snug ${t.variant === "destructive" ? "text-red-100" : "text-gray-500"}`}>
                {t.description}
              </p>
            )}
          </div>
        </div>
      ))}

      <style>{`
        @keyframes slideInRight {
          from { opacity: 0; transform: translateX(100%) scale(0.95); }
          to   { opacity: 1; transform: translateX(0) scale(1); }
        }
      `}</style>
    </div>
  );
}
