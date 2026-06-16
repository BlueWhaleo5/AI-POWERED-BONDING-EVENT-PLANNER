"use client"

import { useState, useEffect } from "react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { useAuth } from "@/lib/auth-context"
import { getMyProposals, getProposalCount } from "@/lib/api"
import { Button } from "@/components/ui/button"
import {
  PlusCircle, Clock, CheckCircle2, AlertCircle,
  FolderOpen, Crown, ArrowRight, Trash2, MapPin, Users,
  Calendar, Compass, Loader2
} from "lucide-react"

const STATUS_MAP: Record<string, { label: string; icon: any; textColor: string; bg: string; bar: string }> = {
  done:       { label: "Hoàn thành", icon: CheckCircle2, textColor: "text-green-700",  bg: "bg-green-50 text-green-700",  bar: "bg-green-500" },
  processing: { label: "Đang xử lý", icon: Loader2,      textColor: "text-blue-700",   bg: "bg-blue-50 text-blue-700",    bar: "bg-blue-500" },
  pending:    { label: "Chờ xử lý",  icon: Clock,        textColor: "text-amber-700",  bg: "bg-amber-50 text-amber-700",  bar: "bg-amber-400" },
  failed:     { label: "Thất bại",   icon: AlertCircle,  textColor: "text-red-700",    bg: "bg-red-50 text-red-700",      bar: "bg-red-500" },
}

const CARD_GRADIENTS = [
  "from-blue-500 to-indigo-500",
  "from-violet-500 to-purple-500",
  "from-emerald-500 to-teal-500",
  "from-rose-500 to-pink-500",
  "from-amber-500 to-orange-500",
]

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString("vi-VN", {
    day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  })
}

function SkeletonCard() {
  return (
    <div className="bg-white border border-gray-100 rounded-2xl overflow-hidden">
      <div className="h-1.5 bg-gray-100 animate-pulse" />
      <div className="p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div className="h-6 w-24 bg-gray-100 rounded-full animate-pulse" />
          <div className="h-7 w-7 bg-gray-100 rounded-lg animate-pulse" />
        </div>
        <div className="flex items-start gap-3">
          <div className="h-11 w-11 rounded-xl bg-gray-100 animate-pulse flex-shrink-0" />
          <div className="flex-1 space-y-2">
            <div className="h-4 bg-gray-100 rounded-full animate-pulse w-full" />
            <div className="h-4 bg-gray-100 rounded-full animate-pulse w-3/4" />
          </div>
        </div>
        <div className="flex gap-2">
          <div className="h-6 w-20 bg-gray-100 rounded-full animate-pulse" />
          <div className="h-6 w-16 bg-gray-100 rounded-full animate-pulse" />
        </div>
        <div className="h-3 w-32 bg-gray-100 rounded-full animate-pulse" />
      </div>
    </div>
  )
}

export default function DashboardPage() {
  const { user, isLoading } = useAuth()
  const router = useRouter()
  const [proposals, setProposals] = useState<any[]>([])
  const [countData, setCountData] = useState<any>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!isLoading && !user) { router.push("/login"); return }
    if (user) {
      Promise.all([getMyProposals(), getProposalCount()])
        .then(([p, c]) => { setProposals(p); setCountData(c) })
        .catch(() => {})
        .finally(() => setLoading(false))
    }
  }, [user, isLoading, router])

  const handleDelete = async (e: React.MouseEvent, id: string) => {
    e.preventDefault()
    if (!window.confirm("Bạn có chắc chắn muốn xóa kế hoạch này? Hành động này không thể hoàn tác.")) return
    try {
      const { deleteProposal } = await import("@/lib/api")
      await deleteProposal(id)
      const [p, c] = await Promise.all([getMyProposals(), getProposalCount()])
      setProposals(p); setCountData(c)
    } catch { alert("Có lỗi xảy ra khi xóa kế hoạch.") }
  }

  const canCreate = countData?.can_create !== false
  const usedSlots = countData?.count ?? 0
  const maxSlots = countData?.limit ?? null
  const firstName = user?.full_name?.split(" ").pop() || "bạn"

  return (
    <div>
      {/* ─── Welcome Header ─── */}
      <div className="bg-gradient-to-br from-green-50 via-emerald-50 to-white border-b">
        <div className="container mx-auto py-8 px-4 max-w-5xl">
          <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-5">
            <div>
              {!isLoading && user && (
                <p className="text-sm font-semibold text-primary mb-1">Xin chào, {firstName} 👋</p>
              )}
              <h1 className="text-2xl font-extrabold">Dự án của tôi</h1>
              <p className="text-gray-500 text-sm mt-1">Quản lý tất cả các kế hoạch bạn đã tạo</p>
            </div>

            <div className="flex items-center gap-3">
              {maxSlots && (
                <div className="bg-white border rounded-2xl px-5 py-3 text-center shadow-sm">
                  <div className="text-2xl font-extrabold leading-none">
                    <span className={usedSlots >= maxSlots ? "text-red-500" : "text-primary"}>{usedSlots}</span>
                    <span className="text-gray-200 font-normal">/{maxSlots}</span>
                  </div>
                  <div className="text-xs text-gray-400 mt-1">kế hoạch đã dùng</div>
                  <div className="mt-2 h-1.5 bg-gray-100 rounded-full overflow-hidden w-full">
                    <div
                      className={`h-full rounded-full transition-all ${usedSlots >= maxSlots ? "bg-red-400" : "bg-primary"}`}
                      style={{ width: `${Math.min(100, (usedSlots / maxSlots) * 100)}%` }}
                    />
                  </div>
                </div>
              )}

              {canCreate ? (
                <Button asChild className="gap-2 h-11 px-5">
                  <Link href="/plan/new">
                    <PlusCircle className="h-4 w-4" /> Tạo kế hoạch mới
                  </Link>
                </Button>
              ) : (
                <Button asChild className="gap-2 h-11 px-5 bg-amber-500 hover:bg-amber-600">
                  <Link href="/profile?tab=subscription">
                    <Crown className="h-4 w-4" /> Nâng cấp Pro
                  </Link>
                </Button>
              )}
            </div>
          </div>
        </div>
      </div>

      <div className="container mx-auto py-8 px-4 max-w-5xl">
        {/* ─── Upgrade banner ─── */}
        {!canCreate && (
          <div className="mb-7 p-5 bg-gradient-to-r from-amber-50 to-orange-50 border border-amber-200 rounded-2xl flex items-center justify-between gap-4">
            <div className="flex items-start gap-4">
              <div className="h-10 w-10 rounded-xl bg-amber-100 flex items-center justify-center flex-shrink-0">
                <Crown className="h-5 w-5 text-amber-500" />
              </div>
              <div>
                <p className="font-bold text-amber-900">Bạn đã đạt giới hạn tài khoản Free</p>
                <p className="text-sm text-amber-700 mt-0.5">Nâng cấp lên gói Pro để tạo không giới hạn kế hoạch và mở khóa nhiều tính năng cao cấp.</p>
              </div>
            </div>
            <Button asChild className="bg-amber-500 hover:bg-amber-600 gap-1.5 flex-shrink-0 rounded-xl">
              <Link href="/profile?tab=subscription">
                Nâng cấp <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </Button>
          </div>
        )}

        {/* ─── Loading skeletons ─── */}
        {(isLoading || loading) ? (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 6 }).map((_, i) => <SkeletonCard key={i} />)}
          </div>

        /* ─── Empty state ─── */
        ) : proposals.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-24 text-center">
            <div className="relative mb-7">
              <div className="h-24 w-24 rounded-3xl bg-gradient-to-br from-primary/20 to-emerald-100 flex items-center justify-center">
                <FolderOpen className="h-11 w-11 text-primary/60" />
              </div>
              <div className="absolute -bottom-2 -right-2 h-9 w-9 rounded-xl bg-gradient-to-br from-primary to-emerald-500 flex items-center justify-center shadow-lg">
                <PlusCircle className="h-5 w-5 text-white" />
              </div>
            </div>
            <h2 className="text-xl font-extrabold mb-2">Chưa có kế hoạch nào</h2>
            <p className="text-gray-500 max-w-sm mb-7 text-sm leading-relaxed">
              Hãy tạo kế hoạch đầu tiên của bạn! BondAI sẽ giúp bạn lên đề xuất chi tiết trong vòng 1 phút.
            </p>
            <Button asChild size="lg" className="gap-2 rounded-xl px-8">
              <Link href="/plan/new">
                <Compass className="h-4 w-4" /> Tạo kế hoạch đầu tiên
              </Link>
            </Button>
          </div>

        /* ─── Plan cards ─── */
        ) : (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {proposals.map((p: any, index: number) => {
              const statusInfo = STATUS_MAP[p.status] || STATUS_MAP.pending
              const StatusIcon = statusInfo.icon
              const title = p.content?.title || "Kế hoạch chưa đặt tên"
              const city = p.input_matrix?.city || ""
              const teamSize = p.input_matrix?.team_size || ""
              const days = p.input_matrix?.duration_days || ""
              const gradient = CARD_GRADIENTS[index % CARD_GRADIENTS.length]

              return (
                <Link key={p.id} href={`/plan/draft?id=${p.id}`}>
                  <div className="bg-white border border-gray-100 rounded-2xl overflow-hidden hover:shadow-xl hover:-translate-y-1 transition-all duration-200 cursor-pointer group h-full flex flex-col">
                    {/* Status accent bar */}
                    <div className={`h-1.5 w-full ${statusInfo.bar}`} />

                    <div className="p-5 flex flex-col flex-1">
                      {/* Status badge + delete */}
                      <div className="flex items-center justify-between mb-4">
                        <div className={`inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1 rounded-full ${statusInfo.bg}`}>
                          <StatusIcon className={`h-3 w-3 ${p.status === "processing" ? "animate-spin" : ""}`} />
                          {statusInfo.label}
                        </div>
                        <Button
                          variant="ghost"
                          size="icon"
                          className="h-7 w-7 text-gray-300 hover:text-red-500 hover:bg-red-50 rounded-lg -mr-1 z-10"
                          onClick={(e) => handleDelete(e, p.id)}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </div>

                      {/* Icon + title */}
                      <div className="flex items-start gap-3 mb-3">
                        <div className={`h-11 w-11 rounded-xl bg-gradient-to-br ${gradient} flex items-center justify-center flex-shrink-0 shadow-sm`}>
                          <Compass className="h-5 w-5 text-white" />
                        </div>
                        <h3 className="font-bold text-base line-clamp-2 group-hover:text-primary transition-colors leading-snug">
                          {title}
                        </h3>
                      </div>

                      {/* Meta chips */}
                      <div className="flex flex-wrap gap-1.5 mb-4">
                        {city && (
                          <span className="inline-flex items-center gap-1 text-xs bg-gray-100 text-gray-600 rounded-full px-2.5 py-1">
                            <MapPin className="h-3 w-3" />{city}
                          </span>
                        )}
                        {teamSize && (
                          <span className="inline-flex items-center gap-1 text-xs bg-gray-100 text-gray-600 rounded-full px-2.5 py-1">
                            <Users className="h-3 w-3" />{teamSize} người
                          </span>
                        )}
                        {days && (
                          <span className="inline-flex items-center gap-1 text-xs bg-gray-100 text-gray-600 rounded-full px-2.5 py-1">
                            <Calendar className="h-3 w-3" />{days} ngày
                          </span>
                        )}
                      </div>

                      {/* Footer */}
                      <div className="mt-auto flex items-center justify-between">
                        <div className="text-xs text-gray-400 flex items-center gap-1">
                          <Clock className="h-3 w-3" />
                          {formatDate(p.created_at)}
                        </div>
                        <span className="text-xs font-semibold text-primary opacity-0 group-hover:opacity-100 transition-opacity">
                          Xem chi tiết →
                        </span>
                      </div>
                    </div>
                  </div>
                </Link>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
