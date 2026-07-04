"use client"

import { useState, useRef, useEffect } from "react"
import { Send, Sparkles, Loader2, Bot } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useToast } from "@/hooks/use-toast"
import { smartModifyProposal } from "@/lib/api"

interface CopilotSidebarProps {
  proposalId: string
  proposal: any
  setProposal: (p: any) => void
  canEdit: boolean
}

export function CopilotSidebar({ proposalId, proposal, setProposal, canEdit }: CopilotSidebarProps) {
  const [messages, setMessages] = useState<{ role: "assistant" | "user"; content: string }[]>([
    { role: "assistant", content: "Chào bạn! Tôi là BondAI Copilot. Bạn muốn điều chỉnh gì trong kế hoạch này (ví dụ: 'Đổi ngân sách nhà hàng xuống 1 triệu', 'Thêm phần teambuilding vào chiều ngày 2')?" }
  ])
  const [input, setInput] = useState("")
  const [isLoading, setIsLoading] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)
  const { toast } = useToast()

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight
    }
  }, [messages])

  const handleSend = async () => {
    if (!input.trim() || !canEdit || isLoading) return
    const userMsg = input.trim()
    setInput("")
    setMessages(prev => [...prev, { role: "user", content: userMsg }])
    setIsLoading(true)

    try {
      const updatedProposal = await smartModifyProposal(proposalId, userMsg)
      setProposal(updatedProposal.content)
      setMessages(prev => [...prev, { role: "assistant", content: "Tôi đã cập nhật kế hoạch theo yêu cầu của bạn! Hãy kiểm tra lại các mục Lịch trình, Ngân sách hoặc Vendors nhé." }])
      toast({ title: "Thành công", description: "Đã áp dụng thay đổi từ AI Copilot." })
    } catch (err: any) {
      toast({ title: "Lỗi", description: err.message || "Lỗi khi gọi AI Copilot.", variant: "destructive" })
      setMessages(prev => [...prev, { role: "assistant", content: "Xin lỗi, đã có lỗi xảy ra khi xử lý yêu cầu của bạn. Vui lòng thử lại sau." }])
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <div className="flex flex-col h-[calc(100vh-160px)] sticky top-24 bg-white dark:bg-slate-950 border rounded-xl shadow-sm overflow-hidden">
      <div className="bg-gradient-to-r from-indigo-500 to-purple-600 p-4 text-white flex items-center gap-2 flex-shrink-0">
        <Bot className="h-5 w-5" />
        <h3 className="font-bold">BondAI Copilot</h3>
      </div>
      
      <div ref={scrollRef} className="flex-1 overflow-y-auto p-4 space-y-4">
        {messages.map((msg, i) => (
          <div key={i} className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
            <div className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-[13px] leading-relaxed shadow-sm ${
              msg.role === "user" 
                ? "bg-primary text-white rounded-br-none" 
                : "bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 rounded-bl-none"
            }`}>
              {msg.content}
            </div>
          </div>
        ))}
        {isLoading && (
          <div className="flex justify-start">
            <div className="bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 rounded-2xl rounded-bl-none px-4 py-2.5 flex items-center gap-2">
              <Loader2 className="h-4 w-4 animate-spin text-primary" />
              <span className="text-[13px]">Đang phân tích...</span>
            </div>
          </div>
        )}
      </div>

      <div className="p-3 bg-slate-50 dark:bg-slate-900 border-t flex-shrink-0">
        {!canEdit ? (
          <div className="text-xs text-center text-gray-500 py-2">Bạn không có quyền chỉnh sửa kế hoạch này.</div>
        ) : (
          <div className="flex gap-2">
            <Input
              value={input}
              onChange={e => setInput(e.target.value)}
              placeholder="Yêu cầu AI điều chỉnh..."
              className="text-[13px] bg-white dark:bg-slate-950"
              onKeyDown={e => { if (e.key === "Enter") handleSend() }}
            />
            <Button size="icon" onClick={handleSend} disabled={!input.trim() || isLoading} className="flex-shrink-0">
              <Send className="h-4 w-4" />
            </Button>
          </div>
        )}
      </div>
    </div>
  )
}
