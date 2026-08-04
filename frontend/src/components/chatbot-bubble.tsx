"use client"

import { useState, useRef, useEffect } from "react"
import { MessageCircle, X, Send, Loader2, Bot, ChevronDown, Minimize2 } from "lucide-react"
import { API_BASE_URL } from "@/lib/api"

interface Message {
  role: "user" | "assistant"
  content: string
}

const WELCOME_MSG: Message = {
  role: "assistant",
  content: "Xin chào! Mình là **Bondy** 👋 – trợ lý AI của Bonding. Mình có thể giúp bạn:\n• Hướng dẫn sử dụng tính năng\n• Hỗ trợ sự cố kỹ thuật\n• Gợi ý địa điểm & hoạt động\n\nBạn cần giúp gì hôm nay?",
}

function renderMarkdown(text: string) {
  // Simple inline markdown: **bold**, *italic*, bullet lists, links
  return text
    .split("\n")
    .map((line, i) => {
      if (line.startsWith("• ") || line.startsWith("- ")) {
        return (
          <li key={i} className="ml-3 text-[13px] leading-relaxed">
            {parseInline(line.slice(2))}
          </li>
        )
      }
      return (
        <p key={i} className="text-[13px] leading-relaxed min-h-[1em]">
          {parseInline(line)}
        </p>
      )
    })
}

function parseInline(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g)
  return parts.map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={`b-${i}`}>{part.slice(2, -2)}</strong>
    }
    
    // Parse links in the remaining text
    const linkParts = part.split(/(\[[^\]]+\]\([^)]+\))/g)
    return linkParts.map((lPart, j) => {
      const match = lPart.match(/^\[([^\]]+)\]\(([^)]+)\)$/)
      if (match) {
        return (
          <a key={`l-${i}-${j}`} href={match[2]} className="text-primary hover:underline font-semibold">
            {match[1]}
          </a>
        )
      }
      return <span key={`s-${i}-${j}`}>{lPart}</span>
    })
  })
}

export function ChatbotBubble({ pageContext }: { pageContext?: string }) {
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState<Message[]>([WELCOME_MSG])
  const [input, setInput] = useState("")
  const [loading, setLoading] = useState(false)
  const [unread, setUnread] = useState(0)
  // Persists for the whole widget session (not derived from the 6-message
  // history window sent to the backend, which can roll the ticket
  // confirmation out of view in a long conversation) — see chat.py:
  // ChatMessage.ticket_already_created / ChatResponse.ticket_created.
  const [ticketCreated, setTicketCreated] = useState(false)
  const bottomRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (open) {
      setUnread(0)
      setTimeout(() => inputRef.current?.focus(), 100)
    }
  }, [open])

  useEffect(() => {
    if (open) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth" })
    }
  }, [messages, open])

  const sendMessage = async (overrideText?: string) => {
    // Accepts an explicit override (used by the quick-suggestion buttons)
    // instead of always reading the `input` state — a setInput() followed by
    // setTimeout(sendMessage, ...) would otherwise fire against whatever
    // `input` was captured in that stale closure (often still ""), silently
    // no-opping instead of sending the suggested message.
    const text = (overrideText ?? input).trim()
    if (!text || loading) return

    const userMsg: Message = { role: "user", content: text }
    setMessages((prev) => [...prev, userMsg])
    setInput("")
    setLoading(true)

    try {
      const history = messages.slice(-6).map((m) => ({ role: m.role, content: m.content }))

      const res = await fetch(`${API_BASE_URL}/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: text,
          context: pageContext,
          history,
          ticket_already_created: ticketCreated,
        }),
      })

      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || "Không thể kết nối AI")
      }

      const data = await res.json()
      const aiMsg: Message = { role: "assistant", content: data.reply }
      setMessages((prev) => [...prev, aiMsg])
      if (data.ticket_created) setTicketCreated(true)

      if (!open) setUnread((n) => n + 1)
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: `⚠️ ${err.message || "Có lỗi xảy ra. Vui lòng thử lại sau."}` },
      ])
    } finally {
      setLoading(false)
    }
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault()
      sendMessage()
    }
  }

  return (
    <>
      {/* ─── Chat Panel ─────────────────────────────────────────────────────── */}
      <div
        className={`fixed bottom-24 right-5 z-[60] w-[360px] max-h-[520px] flex flex-col rounded-2xl shadow-2xl border border-white/20 overflow-hidden transition-all duration-300 origin-bottom-right ${open
          ? "opacity-100 scale-100 pointer-events-auto"
          : "opacity-0 scale-90 pointer-events-none"
          }`}
        style={{
          background:
            "linear-gradient(135deg, rgba(255,255,255,0.92) 0%, rgba(245,247,255,0.95) 100%)",
          backdropFilter: "blur(20px)",
          WebkitBackdropFilter: "blur(20px)",
        }}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 bg-gradient-to-r from-primary to-secondary text-white flex-shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="h-8 w-8 rounded-full bg-white/20 flex items-center justify-center">
              <Bot className="h-4 w-4" />
            </div>
            <div>
              <p className="font-semibold text-sm leading-tight">Bondy</p>
              <p className="text-[10px] text-white/70 leading-tight">Trợ lý Bonding</p>
            </div>
          </div>
          <div className="flex items-center gap-1">
            <button
              onClick={() => setOpen(false)}
              className="h-7 w-7 rounded-full hover:bg-white/20 transition-colors flex items-center justify-center"
            >
              <Minimize2 className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto px-3 py-3 space-y-3 min-h-0">
          {messages.map((msg, i) => (
            <div
              key={i}
              className={`flex gap-2 ${msg.role === "user" ? "flex-row-reverse" : "flex-row"}`}
            >
              {msg.role === "assistant" && (
                <div className="h-6 w-6 rounded-full bg-gradient-to-br from-primary to-secondary flex items-center justify-center flex-shrink-0 mt-0.5">
                  <Bot className="h-3 w-3 text-white" />
                </div>
              )}
              <div
                className={`max-w-[80%] rounded-2xl px-3 py-2 ${msg.role === "user"
                  ? "bg-gradient-to-br from-primary to-secondary text-white rounded-tr-none"
                  : "bg-white/80 text-slate-700 border border-slate-100 rounded-tl-none shadow-sm"
                  }`}
              >
                {msg.role === "assistant" ? (
                  <ul className="space-y-0.5 list-none">{renderMarkdown(msg.content)}</ul>
                ) : (
                  <p className="text-[13px]">{msg.content}</p>
                )}
              </div>
            </div>
          ))}
          {loading && (
            <div className="flex gap-2">
              <div className="h-6 w-6 rounded-full bg-gradient-to-br from-primary to-secondary flex items-center justify-center flex-shrink-0">
                <Bot className="h-3 w-3 text-white" />
              </div>
              <div className="bg-white/80 border border-slate-100 rounded-2xl rounded-tl-none px-3 py-2 shadow-sm">
                <div className="flex items-center gap-1">
                  <div className="h-1.5 w-1.5 rounded-full bg-primary/60 animate-bounce" style={{ animationDelay: "0ms" }} />
                  <div className="h-1.5 w-1.5 rounded-full bg-primary/60 animate-bounce" style={{ animationDelay: "150ms" }} />
                  <div className="h-1.5 w-1.5 rounded-full bg-primary/60 animate-bounce" style={{ animationDelay: "300ms" }} />
                </div>
              </div>
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        {/* Quick suggestions */}
        {messages.length === 1 && (
          <div className="px-3 pb-2 flex flex-wrap gap-1.5">
            {[
              "Hướng dẫn tạo kế hoạch",
              "Gợi ý địa điểm HCM",
              "Lỗi không tải được trang",
            ].map((s) => (
              <button
                key={s}
                onClick={() => sendMessage(s)}
                className="text-[11px] px-2.5 py-1 rounded-full border border-primary/30 text-primary hover:bg-primary/10 transition-colors"
              >
                {s}
              </button>
            ))}
          </div>
        )}

        {/* Input */}
        <div className="px-3 pb-3 pt-1 flex-shrink-0 border-t border-slate-100">
          <div className="flex items-center gap-2 bg-white rounded-xl border border-slate-200 px-3 py-1.5 shadow-sm">
            <input
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Nhập tin nhắn..."
              className="flex-1 text-[13px] bg-transparent outline-none text-slate-700 placeholder:text-slate-400 min-w-0"
              disabled={loading}
            />
            <button
              onClick={() => sendMessage()}
              disabled={!input.trim() || loading}
              className="h-7 w-7 rounded-lg bg-primary flex items-center justify-center text-white hover:bg-primary/90 disabled:opacity-40 disabled:cursor-not-allowed transition-all flex-shrink-0"
            >
              {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
            </button>
          </div>
        </div>
      </div>

      {/* ─── Floating Bubble Button ──────────────────────────────────────────── */}
      <button
        id="chatbot-bubble-btn"
        onClick={() => setOpen((v) => !v)}
        className="fixed bottom-5 right-5 z-[60] h-14 w-14 rounded-full shadow-2xl shadow-primary/30 flex items-center justify-center transition-all duration-300 hover:scale-110 active:scale-95 group"
        style={{
          background: open
            ? "linear-gradient(135deg, #ef4444, #dc2626)"
            : "linear-gradient(135deg, var(--color-primary, #6366f1), var(--color-secondary, #8b5cf6))",
        }}
        aria-label={open ? "Đóng chat" : "Mở Bondy"}
      >
        <div className={`transition-transform duration-300 ${open ? "rotate-0" : "rotate-0"}`}>
          {open ? (
            <ChevronDown className="h-6 w-6 text-white" />
          ) : (
            <MessageCircle className="h-6 w-6 text-white" />
          )}
        </div>
        {/* Unread badge */}
        {unread > 0 && !open && (
          <div className="absolute -top-1 -right-1 h-5 w-5 rounded-full bg-red-500 border-2 border-white flex items-center justify-center">
            <span className="text-[10px] text-white font-bold">{unread}</span>
          </div>
        )}
        {/* Pulse ring when closed */}
        {!open && (
          <div className="absolute inset-0 rounded-full border-2 border-primary/40 animate-ping" />
        )}
      </button>
    </>
  )
}
