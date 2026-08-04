"use client"

import { useRouter } from "next/navigation"
import Link from "next/link"
import { useAuth } from "@/lib/auth-context"
import { getMyProposals, getProposalCount, deleteProposal } from "@/lib/api"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Button } from "@/components/ui/button"
import { GlassCard } from "@/components/ui/glass-card"
import {
  PlusCircle, Clock, CheckCircle2, AlertCircle,
  FolderOpen, Crown, ArrowRight, Trash2, MapPin, Users,
  Calendar, Compass, Loader2, Sparkles, Zap
} from "lucide-react"
import { useTranslation } from "react-i18next"

const STATUS_STYLE: Record<string, { icon: any; textColor: string; bg: string; bar: string; glow: string }> = {
  done: { icon: CheckCircle2, textColor: "text-emerald-400", bg: "bg-emerald-500/10 text-emerald-400 border-emerald-500/20", bar: "bg-emerald-500", glow: "shadow-emerald-500/20" },
  processing: { icon: Loader2, textColor: "text-blue-400", bg: "bg-blue-500/10 text-blue-400 border-blue-500/20", bar: "bg-blue-500", glow: "shadow-blue-500/20" },
  pending: { icon: Clock, textColor: "text-amber-400", bg: "bg-amber-500/10 text-amber-400 border-amber-500/20", bar: "bg-amber-500", glow: "shadow-amber-500/20" },
  failed: { icon: AlertCircle, textColor: "text-red-400", bg: "bg-red-500/10 text-red-400 border-red-500/20", bar: "bg-red-500", glow: "shadow-red-500/20" },
}

const CARD_GRADIENTS = [
  "from-slate-500 to-slate-700",
  "from-indigo-500 to-blue-700",
  "from-teal-500 to-emerald-700",
  "from-violet-500 to-purple-700",
  "from-blue-500 to-cyan-700",
]

function formatDate(iso: string) {
  return new Date(iso).toLocaleDateString("vi-VN", {
    day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  })
}

function SkeletonCard() {
  return (
    <div className="glass border border-white/5 rounded-2xl overflow-hidden animate-pulse">
      <div className="h-1.5 bg-white/10" />
      <div className="p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div className="h-6 w-24 bg-white/10 rounded-full" />
          <div className="h-7 w-7 bg-white/5 rounded-lg" />
        </div>
        <div className="flex items-start gap-3">
          <div className="h-11 w-11 rounded-xl bg-white/10 flex-shrink-0" />
          <div className="flex-1 space-y-2">
            <div className="h-4 bg-white/10 rounded-full w-full" />
            <div className="h-4 bg-white/5 rounded-full w-3/4" />
          </div>
        </div>
        <div className="flex gap-2">
          <div className="h-6 w-20 bg-white/5 rounded-full" />
          <div className="h-6 w-16 bg-white/5 rounded-full" />
        </div>
        <div className="h-3 w-32 bg-white/5 rounded-full" />
      </div>
    </div>
  )
}

export default function DashboardPage() {
  const { t } = useTranslation()
  const { user, isLoading: authLoading } = useAuth()
  const router = useRouter()
  const qc = useQueryClient()

  const { data: proposals = [], isLoading: proposalsLoading } = useQuery({
    queryKey: ["proposals"],
    queryFn: getMyProposals,
    enabled: !!user,
  })

  const { data: countData } = useQuery({
    queryKey: ["proposals", "count"],
    queryFn: getProposalCount,
    enabled: !!user,
  })

  const handleDelete = async (e: React.MouseEvent, id: string) => {
    e.preventDefault()
    if (!window.confirm(t("dashboard.confirm_delete"))) return
    try {
      await deleteProposal(id)
      qc.invalidateQueries({ queryKey: ["proposals"] })
    } catch { alert(t("dashboard.delete_error")) }
  }

  const canCreate = countData?.can_create !== false
  const usedSlots = countData?.count ?? 0
  const maxSlots = countData?.limit ?? null
  // Free plan has two independent caps enforced by POST /proposals/generate:
  // 5 stored in total AND 3 created per calendar month — `canCreate` above
  // already reflects both, but showing only the stored count would hide
  // *why* creation is blocked when it's actually the monthly cap that hit.
  const monthlyUsed = countData?.monthly_count ?? null
  const monthlyLimit = countData?.monthly_limit ?? null
  const firstName = user?.full_name?.split(" ").pop() || "bạn"

  return (
    <div className="min-h-screen">
      {/* ─── Ambient BG ─── */}
      <div className="fixed inset-0 -z-10 bg-background">
        <div className="absolute top-0 left-1/4 w-[600px] h-[500px] bg-primary/5 rounded-full blur-3xl" />
        <div className="absolute bottom-0 right-1/4 w-[500px] h-[400px] bg-secondary/5 rounded-full blur-3xl" />
      </div>

      {/* ─── Welcome Header ─── */}
      <div className="border-b border-white/5 bg-background/60 backdrop-blur-xl">
        <div className="container mx-auto py-8 px-4 max-w-5xl">
          <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-5">
            <div>
              {!authLoading && user && (
                <p className="text-sm font-semibold text-muted-foreground mb-1 flex items-center gap-1.5">
                  <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse inline-block" />
                  {t("dashboard.greeting")}, {firstName}
                </p>
              )}
              <h1 className="text-3xl font-heading font-black tracking-tight">{t("dashboard.title")}</h1>
              <p className="text-muted-foreground text-sm mt-1">{t("dashboard.subtitle")}</p>
            </div>

            <div className="flex items-center gap-3">
              {maxSlots && (
                <GlassCard className="px-5 py-3 text-center border-white/10">
                  <div className="text-2xl font-heading font-black leading-none mb-1">
                    <span className={usedSlots >= maxSlots ? "text-red-400" : "text-foreground"}>{usedSlots}</span>
                    <span className="text-muted-foreground font-normal text-base">/{maxSlots}</span>
                  </div>
                  <div className="text-xs text-muted-foreground mb-2">{t("dashboard.events_created")}</div>
                  <div className="h-1.5 bg-white/5 rounded-full overflow-hidden w-full">
                    <div
                      className={`h-full rounded-full transition-all ${usedSlots >= maxSlots ? "bg-red-500" : "bg-primary"}`}
                      style={{ width: `${Math.min(100, (usedSlots / maxSlots) * 100)}%` }}
                    />
                  </div>
                  {monthlyLimit != null && (
                    <div className={`text-[11px] mt-1.5 ${monthlyUsed >= monthlyLimit ? "text-red-400" : "text-muted-foreground"}`}>
                      {monthlyUsed}/{monthlyLimit} {t("dashboard.events_created_this_month")}
                    </div>
                  )}
                </GlassCard>
              )}

              {canCreate ? (
                <Button asChild className="gap-2 h-11 px-6 rounded-full font-bold bg-foreground text-background hover:bg-foreground/90 shadow-lg hover:shadow-xl transition-all">
                  <Link href="/plan/new">
                    <PlusCircle className="h-4 w-4" /> {t("dashboard.create_event")}
                  </Link>
                </Button>
              ) : (
                <Button asChild className="gap-2 h-11 px-6 rounded-full font-bold bg-amber-500 hover:bg-amber-600 text-white shadow-lg shadow-amber-500/30">
                  <Link href="/profile?tab=subscription">
                    <Crown className="h-4 w-4" /> {t("dashboard.upgrade_pro")}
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
          <GlassCard className="mb-7 p-5 border-amber-500/20 bg-amber-500/5">
            <div className="flex items-center justify-between gap-4">
              <div className="flex items-start gap-4">
                <div className="h-10 w-10 rounded-xl bg-amber-500/20 flex items-center justify-center flex-shrink-0">
                  <Crown className="h-5 w-5 text-amber-400" />
                </div>
                <div>
                  <p className="font-bold text-amber-400">{t("dashboard.limit_title")}</p>
                  <p className="text-sm text-amber-400/70 mt-0.5">{t("dashboard.limit_desc")}</p>
                </div>
              </div>
              <Button asChild className="bg-amber-500 hover:bg-amber-600 gap-1.5 flex-shrink-0 rounded-full text-white">
                <Link href="/profile?tab=subscription">
                  {t("dashboard.upgrade")} <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </Button>
            </div>
          </GlassCard>
        )}

        {/* ─── Loading skeletons ─── */}
        {(authLoading || proposalsLoading) ? (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 6 }).map((_, i) => <SkeletonCard key={i} />)}
          </div>
        ) : proposals.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-24 text-center">
            {/* ─── Empty state ─── */}
            <GlassCard className="relative p-12 max-w-md mx-auto border-white/10 overflow-hidden">
              <div className="absolute inset-0 bg-gradient-to-br from-primary/5 to-secondary/5" />
              <div className="relative z-10">
                <div className="relative mb-7 inline-block">
                  <div className="h-24 w-24 rounded-3xl bg-white/5 border border-white/10 flex items-center justify-center">
                    <FolderOpen className="h-11 w-11 text-muted-foreground" />
                  </div>
                  <div className="absolute -bottom-2 -right-2 h-9 w-9 rounded-xl bg-primary flex items-center justify-center shadow-lg shadow-primary/30">
                    <Sparkles className="h-5 w-5 text-primary-foreground" />
                  </div>
                </div>
                <h2 className="text-2xl font-heading font-black mb-3">{t("dashboard.empty_title")}</h2>
                <p className="text-muted-foreground mb-7 leading-relaxed">
                  {t("dashboard.empty_desc")}
                </p>
                <Button asChild size="lg" className="gap-2 rounded-full px-8 font-bold bg-foreground text-background hover:bg-foreground/90 shadow-lg hover:shadow-xl transition-all">
                  <Link href="/plan/new">
                    <Zap className="h-4 w-4 fill-current" /> {t("dashboard.empty_cta")}
                  </Link>
                </Button>
              </div>
            </GlassCard>
          </div>
        ) : (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {/* ─── Plan cards ─── */}
            {proposals.map((p: any, index: number) => {
              const statusKey = STATUS_STYLE[p.status] ? p.status : "pending"
              const statusInfo = STATUS_STYLE[statusKey]
              const statusLabel = t(`dashboard.status_${statusKey}`)
              const StatusIcon = statusInfo.icon
              const title = p.title || t("dashboard.untitled")
              const city = p.input_matrix?.city || ""
              const teamSize = p.input_matrix?.team_size || ""
              const days = p.input_matrix?.duration_days || ""
              const gradient = CARD_GRADIENTS[index % CARD_GRADIENTS.length]
              const totalCost = p.budget_total

              return (
                <Link key={p.id} href={`/plan/draft?id=${p.id}`}>
                  <div className={`glass border border-white/5 rounded-2xl overflow-hidden hover:shadow-2xl ${statusInfo.glow} hover:-translate-y-1 transition-all duration-300 cursor-pointer group h-full flex flex-col`}>
                    {/* Status accent bar */}
                    <div className={`h-1 w-full ${statusInfo.bar}`} />

                    <div className="p-5 flex flex-col flex-1">
                      {/* Status badge + delete */}
                      <div className="flex items-center justify-between mb-4">
                        <div className={`inline-flex items-center gap-1.5 text-xs font-semibold px-3 py-1 rounded-full border ${statusInfo.bg}`}>
                          <StatusIcon className={`h-3 w-3 ${p.status === "processing" ? "animate-spin" : ""}`} />
                          {statusLabel}
                        </div>
                        <Button
                          variant="ghost"
                          size="icon"
                          className="h-7 w-7 text-muted-foreground/30 hover:text-red-400 hover:bg-red-500/10 rounded-lg -mr-1 z-10 transition-colors"
                          onClick={(e) => handleDelete(e, p.id)}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </div>

                      {/* Icon + title */}
                      <div className="flex items-start gap-3 mb-3">
                        <div className={`h-11 w-11 rounded-xl bg-gradient-to-br ${gradient} flex items-center justify-center flex-shrink-0 shadow-lg`}>
                          <Compass className="h-5 w-5 text-white" />
                        </div>
                        <h3 className="font-heading font-bold text-base line-clamp-2 group-hover:text-primary transition-colors leading-snug">
                          {title}
                        </h3>
                      </div>

                      {/* Meta chips */}
                      <div className="flex flex-wrap gap-1.5 mb-4">
                        {city && (
                          <span className="inline-flex items-center gap-1 text-xs bg-white/5 text-muted-foreground border border-white/5 rounded-full px-2.5 py-1">
                            <MapPin className="h-3 w-3" />{city}
                          </span>
                        )}
                        {teamSize && (
                          <span className="inline-flex items-center gap-1 text-xs bg-white/5 text-muted-foreground border border-white/5 rounded-full px-2.5 py-1">
                            <Users className="h-3 w-3" />{teamSize} {t("dashboard.people")}
                          </span>
                        )}
                        {days && (
                          <span className="inline-flex items-center gap-1 text-xs bg-white/5 text-muted-foreground border border-white/5 rounded-full px-2.5 py-1">
                            <Calendar className="h-3 w-3" />{days} {t("dashboard.days")}
                          </span>
                        )}
                        {totalCost > 0 && (
                          <span className="inline-flex items-center gap-1 text-xs bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 font-medium rounded-full px-2.5 py-1">
                            {totalCost.toLocaleString('vi-VN')} đ
                          </span>
                        )}
                      </div>

                      {/* Footer */}
                      <div className="mt-auto flex items-center justify-between">
                        <div className="text-xs text-muted-foreground flex items-center gap-1">
                          <Clock className="h-3 w-3" />
                          {formatDate(p.created_at)}
                        </div>
                        <span className="text-xs font-semibold text-primary opacity-0 group-hover:opacity-100 transition-opacity flex items-center gap-1">
                          {t("dashboard.view_details")} <ArrowRight className="h-3 w-3" />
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
