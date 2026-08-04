"use client"

import { useState, useEffect, useMemo, Suspense, useCallback } from "react"
import { useSearchParams, useRouter } from "next/navigation"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog"
import { Sparkles, Download, Save, Share2, Loader2, Users, BedDouble, Bus, Clock, Info, Lightbulb, MapPin, ExternalLink, Banknote, Search, Copy, Filter, MessageSquare, ThumbsUp, UserPlus, X, Briefcase, ArrowRight, Utensils, Music, Camera } from "lucide-react"
import { getProposal, exportProposalUrl, createShareLink, getVotes, allocateProposal, updateProposal, updateChecklistProgress, searchVenues, setCoEditor, removeCoEditor, getVenueSuggestions, getComments, addComment, uploadTshirtChart, summarizeProposalVotes, getAlgorithmicVenueSuggestions } from "@/lib/api"
import { useToast } from "@/hooks/use-toast"
import { useWorkspace } from "@/hooks/use-workspace"
import { PresenceBar } from "@/components/presence-bar"
import { CopilotSidebar } from "@/components/copilot-sidebar"
import { useAuth } from "@/lib/auth-context"
import Link from "next/link"
import { useTranslation } from "react-i18next"

export default function DraftPlanPage() {
  return (
    <Suspense fallback={<div>Loading...</div>}>
      <DraftPlanContent />
    </Suspense>
  )
}

function DraftPlanContent() {
  const searchParams = useSearchParams()
  const router = useRouter()
  const { user } = useAuth()
  const { t } = useTranslation()
  const proposalId = searchParams.get("id")
  const [proposal, setProposal] = useState<any>(null)
  const [proposalInputMatrix, setProposalInputMatrix] = useState<any>(null) // lưu riêng để Venue Explorer dùng
  const [proposalMeta, setProposalMeta] = useState<any>(null) // {created_by, co_editor_id} — dùng để tính quyền chỉnh sửa
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [votesData, setVotesData] = useState<any>({ votes: [], total_responses: 0 })
  const [shareUrl, setShareUrl] = useState("")
  const [allocating, setAllocating] = useState(false)
  const [allocationResult, setAllocationResult] = useState<any>(null)
  const [aiSummary, setAiSummary] = useState<string>("")
  const [summarizing, setSummarizing] = useState<boolean>(false)
  const [isEditing, setIsEditing] = useState(false)
  const [saving, setSaving] = useState(false)
  const [selectedActivity, setSelectedActivity] = useState<any>(null)

  // Save-conflict detection: the editor has no field-level live merge (see
  // useWorkspace's onCellChange — presence/cursor only for now), so instead
  // of silently letting a second save clobber a first one, we track the
  // `updated_at` we last loaded and warn before overwriting a newer save.
  const [loadedUpdatedAt, setLoadedUpdatedAt] = useState<string | null>(null)
  const [updateAvailable, setUpdateAvailable] = useState<{ updated_by_name: string; updated_at: string } | null>(null)
  const [showConflictDialog, setShowConflictDialog] = useState(false)

  // Co-editor (chỉ creator được quản lý)
  const [coEditorEmail, setCoEditorEmail] = useState("")
  const [coEditorName, setCoEditorName] = useState("")
  const [savingCoEditor, setSavingCoEditor] = useState(false)

  // Đề xuất từ nhóm (qua link vote)
  const [suggestions, setSuggestions] = useState<any[]>([])
  const [suggestionsLoading, setSuggestionsLoading] = useState(false)

  // Bình luận theo từng mục
  const [commentItemRef, setCommentItemRef] = useState("general")
  const [comments, setComments] = useState<any[]>([])
  const [newComment, setNewComment] = useState("")
  const [commentsLoading, setCommentsLoading] = useState(false)
  const [postingComment, setPostingComment] = useState(false)

  const canEdit = !!proposalMeta && !!user && (user.id === proposalMeta.created_by || user.id === proposalMeta.co_editor_id)
  const isCreator = !!proposalMeta && !!user && user.id === proposalMeta.created_by

  // Venue Explorer State
  const [explorerQuery, setExplorerQuery] = useState("")
  const [explorerCategory, setExplorerCategory] = useState("all")
  const [explorerVenues, setExplorerVenues] = useState<any[]>([])
  const [explorerLoading, setExplorerLoading] = useState(false)

  const { toast } = useToast()

  // ── Collaborative Workspace (Socket.IO) ───────────────────────────────────
  const { connected, presence, emitCursorMove } = useWorkspace({
    workspaceId: proposalId,
    userId: user?.id ?? "",
    userName: user?.full_name || user?.email || t("common.user_fallback"),
    // When another user changes a cell, apply the update locally
    onCellChange: (cellId, value, fromUserId) => {
      // Cells are dot-path: e.g. "timeline.0.2.activity"
      // For now: just trigger a refresh toast (full OT is Phase 3)
      toast({
        title: t("plan_draft.toast_colleague_update_title"),
        description: t("plan_draft.toast_colleague_update_desc", { cellId }),
      })
    },
    // Someone else saved this proposal — the local view has no live merge,
    // so surface it as a dismissible banner instead of the user only
    // finding out when their own save gets rejected as a conflict.
    onProposalUpdated: (event) => {
      if (event.updated_by_user_id === user?.id) return // our own save echoed back
      setUpdateAvailable(event)
    },
  })

  const handleTabChange = (tab: string) => {
    emitCursorMove(tab)
  }

  const handleCopyVenueName = (name: string) => {
    navigator.clipboard.writeText(name)
    toast({
      title: t("plan_draft.toast_copied_title"),
      description: t("plan_draft.toast_copied_desc", { name }),
    })
  }

  // Set các tên địa điểm ĐÃ CÓ trong lịch trình hoặc danh sách đề xuất chính.
  // Deliberately depends on `proposal.schedule`/`proposal.recommended_venues`
  // (not the whole `proposal` object) — every setProposal() call creates a
  // new top-level object even for edits that don't touch these fields (e.g.
  // budget), but a shallow spread keeps the nested array references stable
  // when they're untouched. Depending on the whole object would recompute
  // (and return a brand-new Set, breaking referential equality) on every
  // keystroke anywhere in the document, which the Explorer-fetch effect
  // below is watching for changes on.
  const chosenVenueNames = useMemo(() => {
    const names = new Set<string>()
    if (proposal?.schedule) {
      proposal.schedule.forEach((day: any) => {
        day.timeline?.forEach((item: any) => {
          if (item.venue_name && item.venue_name.length > 3) {
            const vLower = item.venue_name.trim().toLowerCase()
            // Bỏ qua tên mô tả chung chung để không chặn nhầm các địa điểm gợi ý thật
            if (!vLower.includes("nhà hàng địa phương") && !vLower.includes("khách sạn/resort") && !vLower.includes("nhà hàng resort") && !vLower.includes("địa điểm du lịch")) {
              names.add(vLower)
            }
          }
        })
      })
    }
    if (proposal?.recommended_venues) {
      proposal.recommended_venues.forEach((v: any) => {
        if (v.venue_name) names.add(v.venue_name.trim().toLowerCase())
      })
    }
    return names
  }, [proposal?.schedule, proposal?.recommended_venues])

  // Tổng hợp tất cả GỢI Ý BỔ SUNG (từ DB + AI activity_suggestions), LOẠI TRỪ các địa điểm đã có trong lịch trình
  const displaySuggestions = useMemo(() => {
    const result: any[] = []
    const addedNames = new Set<string>()

    // 1. Gợi ý từ DB / Local Knowledge Base
    explorerVenues.forEach((item: any) => {
      const v = item.venue || item
      const vName = v.name || v.venue_name || ""
      const normName = vName.trim().toLowerCase()
      if (normName && !chosenVenueNames.has(normName) && !addedNames.has(normName)) {
        addedNames.add(normName)

        // Chuẩn hóa nhãn phân loại loại hình
        let rawType = v.type || (v.venue_types && v.venue_types[0]) || "Địa điểm"
        const lowerRaw = rawType.toLowerCase()
        if (lowerRaw.includes("lưu trú") || lowerRaw.includes("hotel") || lowerRaw.includes("resort") || lowerRaw.includes("homestay") || lowerRaw.includes("khách sạn")) {
          rawType = "Nghỉ dưỡng"
        }

        result.push({
          name: vName,
          type: rawType,
          price_note: v.price_note || (v.price_per_person > 0 ? `~${v.price_per_person.toLocaleString()} VNĐ/người` : "Báo giá nhóm"),
          description: v.description || v.address || "Gợi ý địa điểm nổi bật tương đồng cho chuyến đi",
          highlights: v.highlights || v.venue_types || [],
          rating: v.rating || v.avg_rating,
          source: v.source || "db",
          venue_id: v.id,
          map_link: v.data_sources?.google_maps_url,
        })
      }
    })

    // 2. Gợi ý tương đồng bổ sung từ AI proposal (activity_suggestions)
    if (proposal?.activity_suggestions && Array.isArray(proposal.activity_suggestions)) {
      proposal.activity_suggestions.forEach((item: any) => {
        const vName = item.name || item.venue_name || ""
        const normName = vName.trim().toLowerCase()
        if (normName && !chosenVenueNames.has(normName) && !addedNames.has(normName)) {
          addedNames.add(normName)
        let rawType = item.type || "Gợi ý tương đồng"
        const lowerRaw = rawType.toLowerCase()
        if (lowerRaw.includes("lưu trú") || lowerRaw.includes("hotel") || lowerRaw.includes("resort") || lowerRaw.includes("homestay") || lowerRaw.includes("khách sạn")) {
          rawType = "Nghỉ dưỡng"
        }

        result.push({
          name: vName,
          type: rawType,
          price_note: item.price_note || (item.estimated_cost > 0 ? `~${item.estimated_cost.toLocaleString()} VNĐ` : "Tham khảo"),
          description: item.description || item.suitable_for || "Gợi ý địa điểm/hoạt động tương đồng thay thế cho chuyến đi",
          highlights: [item.suitable_for || "Phù hợp teambuilding"].filter(Boolean),
          source: "ai",
          venue_id: item.venue_id,
          map_link: item.map_link,
        })
        }
      });
    }

    // Lọc theo từ khóa người dùng gõ
    let filtered = result
    if (explorerQuery.trim().length > 0) {
      const q = explorerQuery.trim().toLowerCase()
      filtered = filtered.filter(item => item.name.toLowerCase().includes(q) || item.description.toLowerCase().includes(q) || item.type.toLowerCase().includes(q))
    }

    // Lọc theo Category nếu người dùng chọn tab
    if (explorerCategory !== "all") {
      filtered = filtered.filter((item) => {
        const t = (item.type || "").toLowerCase()
        const desc = (item.description || "").toLowerCase()
        const name = (item.name || "").toLowerCase()
        const text = `${t} ${desc} ${name}`

        if (explorerCategory === "resort") {
          return t.includes("lưu trú") || t.includes("hotel") || t.includes("resort") || t.includes("nghỉ") || text.includes("khách sạn") || text.includes("villa") || text.includes("homestay")
        }
        if (explorerCategory === "restaurant") {
          return t.includes("ăn") || t.includes("nhà hàng") || t.includes("restaurant") || t.includes("cafe") || text.includes("quán") || text.includes("hải sản") || text.includes("ẩm thực") || text.includes("bún") || text.includes("lẩu")
        }
        if (explorerCategory === "activity") {
          return t.includes("vui chơi") || t.includes("tham quan") || t.includes("activity") || t.includes("ngoài trời") || text.includes("tắm") || text.includes("biển") || text.includes("công viên") || text.includes("tháp") || text.includes("đảo") || text.includes("di tích") || text.includes("teambuilding") || text.includes("suối")
        }
        if (explorerCategory === "entertainment") {
          return t.includes("giải trí") || t.includes("karaoke") || t.includes("bar") || text.includes("lounge") || text.includes("pub") || text.includes("nightlife") || text.includes("club") || text.includes("show")
        }
        return true
      })
    }

    return filtered
  }, [explorerVenues, proposal, chosenVenueNames, explorerCategory, explorerQuery])

  // Fetch gợi ý địa điểm bằng thuật toán local (0 AI API calls)
  useEffect(() => {
    if (!proposalInputMatrix?.city) return;

    const fetchExplorer = async () => {
      setExplorerLoading(true)
      try {
        const excludeList = Array.from(chosenVenueNames);
        // Luôn fetch toàn bộ danh mục gợi ý địa điểm của thành phố để lọc client-side 0ms mượt mà
        const res = await getAlgorithmicVenueSuggestions(
          proposalInputMatrix.city,
          excludeList,
          "all",
          50
        );
        if (Array.isArray(res) && res.length > 0) {
          setExplorerVenues(res);
        } else {
          const sRes = await searchVenues(explorerQuery, proposalInputMatrix.city, []);
          setExplorerVenues(Array.isArray(sRes) ? sRes : []);
        }
      } catch (err) {
        setExplorerVenues([]);
      } finally {
        setExplorerLoading(false)
      }
    }

    const delayDebounceFn = setTimeout(() => {
      fetchExplorer()
    }, 200)

    return () => clearTimeout(delayDebounceFn)
    // explorerQuery is included so the fallback branch (searchVenues, used
    // when the primary algorithmic endpoint returns nothing) re-queries as
    // the user types instead of staying pinned to whichever query was
    // active the last time this effect happened to re-run for another
    // reason. The primary branch ignores it (filtering by query is done
    // client-side in displaySuggestions), so this only adds a redundant
    // "all" re-fetch in that case — debounced, so low cost.
  }, [proposalInputMatrix, chosenVenueNames, explorerQuery])

  useEffect(() => {
    if (!proposalId) {
      router.push("/plan/new")
      return
    }

    let isPolling = true;

    const poll = async () => {
      if (!isPolling) return;
      try {
        const data = await getProposal(proposalId)
        if (data.status === "done") {
          // Lưu content vào proposal state để hiển thị/edit
          setProposal(data.content)
          // Lưu input_matrix riêng để Venue Explorer dùng
          setProposalInputMatrix(data.input_matrix)
          // Lưu created_by/co_editor_id để tính quyền chỉnh sửa
          setProposalMeta({ id: data.id, created_by: data.created_by, co_editor_id: data.co_editor_id })
          setLoadedUpdatedAt(data.updated_at)
          setUpdateAvailable(null)
          if (data.co_editor_id) {
            setCoEditorName(data.co_editor_email || data.co_editor_id)
          }
          setLoading(false)
        } else if (data.status === "failed") {
          const errMsg = data.error_message
            ? t("plan_draft.error_generate_failed", { msg: data.error_message })
            : t("plan_draft.error_generate_failed_retry")
          setError(errMsg)
          setLoading(false)
        } else {
          // Poll again in 3 seconds
          setTimeout(poll, 3000)
        }
      } catch (err) {
        setError(t("plan_draft.error_load_failed"))
        setLoading(false)
      }
    }

    poll()

    const pollVotes = async () => {
      try {
        const vData = await getVotes(proposalId)
        setVotesData(vData)
      } catch (e) { }
      if (isPolling) {
        setTimeout(pollVotes, 30000)  // Poll every 30s instead of 5s
      }
    }
    pollVotes()

    return () => {
      isPolling = false;
    }
  }, [proposalId, router])

  const handleExport = async (format: string) => {
    if (!proposalId) return
    try {
      const blob = await exportProposalUrl(proposalId, format)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement("a")
      a.href = url
      a.download = `proposal_${proposalId}.${format}`
      a.click()
    } catch (err: any) {
      alert(err.message || t("plan_draft.error_export_failed", { format }))
    }
  }

  const handleShare = async () => {
    if (!proposalId) return
    try {
      const res = await createShareLink(proposalId)
      const link = `${window.location.origin}${res.voting_url}`
      setShareUrl(link)
    } catch (err) {
      alert(t("plan_draft.error_share_link_failed"))
    }
  }

  const [busCapacity, setBusCapacity] = useState<number>(45)

  const handleAllocation = async () => {
    if (!proposalId) return
    setAllocating(true)
    try {
      const res = await allocateProposal(proposalId, busCapacity)
      setAllocationResult(res)
    } catch (err: any) {
      alert(err.message)
    } finally {
      setAllocating(false)
    }
  }

  const handleSummarizeVotes = async () => {
    if (!proposalId) return
    setSummarizing(true)
    try {
      const res = await summarizeProposalVotes(proposalId)
      setAiSummary(res.summary)
    } catch (err: any) {
      alert(err.message || t("plan_draft.error_summarize_failed"))
    } finally {
      setSummarizing(false)
    }
  }

  const handleSetCoEditor = async () => {
    if (!proposalId || !coEditorEmail.trim()) return
    setSavingCoEditor(true)
    try {
      const data = await setCoEditor(proposalId, coEditorEmail.trim())
      setProposalMeta({ id: data.id, created_by: data.created_by, co_editor_id: data.co_editor_id })
      setCoEditorName(data.co_editor_name || data.co_editor_id || "")
      setCoEditorEmail("")
      toast({ title: t("plan_draft.toast_success"), description: t("plan_draft.toast_co_editor_added", { name: data.co_editor_name || coEditorEmail }) })
    } catch (err: any) {
      toast({ title: t("plan_draft.toast_error"), description: err.message || t("plan_draft.toast_co_editor_add_failed"), variant: "destructive" })
    } finally {
      setSavingCoEditor(false)
    }
  }

  const [uploadingChart, setUploadingChart] = useState(false)

  const handleUploadChart = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!proposalId || !e.target.files || e.target.files.length === 0) return
    const file = e.target.files[0]
    setUploadingChart(true)
    try {
      const data = await uploadTshirtChart(proposalId, file)
      setProposal({ ...proposal!, tshirt_chart: data.tshirt_chart })
      toast({ title: t("plan_draft.toast_success"), description: t("plan_draft.toast_chart_uploaded") })
    } catch (err: any) {
      toast({ title: t("plan_draft.toast_error"), description: err.message || t("plan_draft.toast_chart_upload_failed"), variant: "destructive" })
    } finally {
      setUploadingChart(false)
    }
  }

  const [savingDateOptions, setSavingDateOptions] = useState(false)

  // date_options: khoảng thời gian ứng viên (ngày đi - ngày về) do người tạo
  // cấu hình để nhân viên bình chọn ở form vote ("2. Chọn Ngày đi (Khảo
  // sát)"). Mỗi lựa chọn là { start, end } (yyyy-mm-dd) — cho phép các
  // lựa chọn có độ dài chuyến đi khác nhau, không còn suy ra ngày về từ
  // duration_days cố định của kế hoạch nữa. Lưu trực tiếp mỗi lần thay đổi
  // (không chờ nút "Lưu" chung của trang) vì mục này nằm riêng trong tab
  // Bình chọn, giống cách share link / bảng size áo tự lưu ngay.
  //
  // Tương thích ngược: các proposal cũ lưu date_options dạng string[] (chỉ
  // ngày đi) — chuẩn hoá về { start, end } khi đọc, ghi lại luôn thành object
  // khi người dùng chỉnh sửa bất kỳ dòng nào.
  type DateRangeOption = { start: string; end: string }
  const normalizeDateOption = (entry: unknown): DateRangeOption =>
    typeof entry === "string" ? { start: entry, end: entry } : (entry as DateRangeOption) || { start: "", end: "" }
  const dateOptionMinISO = new Date().toISOString().slice(0, 10)
  const dateOptionMaxISO = new Date(new Date().setFullYear(new Date().getFullYear() + 5)).toISOString().slice(0, 10)

  // Native <input type="date"> reports intermediate values while a segment
  // is still mid-typing (e.g. typing "2026" digit-by-digit can briefly
  // report the whole date as "0002-07-27") — if every keystroke saves
  // straight to the server (as this used to), a React re-render lands
  // mid-typing and the browser resets ALL THREE segments back to empty,
  // which looked like "day and month disappear while typing the year".
  // Fix: onChange only updates LOCAL draft state (never rejected, never
  // triggers a save/re-render round-trip while typing) — persisting to the
  // server happens only on blur, once the user has actually finished with
  // that field.
  const [localDateOptions, setLocalDateOptions] = useState<DateRangeOption[] | null>(null)
  useEffect(() => {
    // `proposal` loads asynchronously (still null on first render) — only
    // (re)sync local state the moment it actually finishes loading (or when
    // switching to a different proposal id), NOT on every subsequent
    // `proposal` update, or a save triggered by some other field would
    // clobber whatever the user is mid-typing here. Depending on `!!proposal`
    // (not `proposal` itself) means this only re-fires on that null→loaded
    // transition, not on every re-render once it's loaded.
    if (!proposal) return
    setLocalDateOptions((proposal.date_options || []).map(normalizeDateOption))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [proposalId, !!proposal])
  const dateOptionsList: DateRangeOption[] = localDateOptions ?? (proposal?.date_options || []).map(normalizeDateOption)

  const saveDateOptions = async (opts: DateRangeOption[]) => {
    if (!proposalId) return
    setLocalDateOptions(opts)
    const updatedProposal = { ...proposal, date_options: opts }
    setProposal(updatedProposal)
    setSavingDateOptions(true)
    try {
      const res = await updateProposal(proposalId as string, updatedProposal)
      if (res && res.content) setProposal(res.content)
    } catch (err: any) {
      toast({ title: t("plan_draft.toast_error"), description: err.message || t("plan_draft.toast_date_options_save_failed"), variant: "destructive" })
    } finally {
      setSavingDateOptions(false)
    }
  }

  const handleAddDateOption = () => saveDateOptions([...dateOptionsList, { start: "", end: "" }])
  const handleRemoveDateOption = (idx: number) => saveDateOptions(dateOptionsList.filter((_, i) => i !== idx))

  // Typing: local-only, no network call, no validation that could reject a
  // keystroke — lets the browser's own date-input widget behave completely
  // normally regardless of typing order.
  const handleDateOptionChange = (idx: number, field: "start" | "end", value: string) => {
    const opts = dateOptionsList.map((o) => ({ ...o }))
    opts[idx][field] = value
    setLocalDateOptions(opts)
  }

  // Leaving the field: now it's safe to validate + persist.
  const handleDateOptionBlur = (idx: number, field: "start" | "end") => {
    const opts = dateOptionsList.map((o) => ({ ...o }))
    const value = opts[idx][field]
    if (value) {
      const year = Number(value.slice(0, 4))
      const thisYear = new Date().getFullYear()
      if (!year || year < thisYear || year > thisYear + 5) {
        // Incomplete/implausible — discard rather than save garbage; the
        // field just goes back to empty for the user to retry.
        opts[idx][field] = ""
        setLocalDateOptions(opts)
        return
      }
    }
    // Keep end from ever being before start — clamp instead of allowing an
    // invalid range to sit there confusing voters.
    if (field === "start" && opts[idx].end && opts[idx].end < value) opts[idx].end = value
    saveDateOptions(opts)
  }

  const handleRemoveCoEditor = async () => {
    if (!proposalId) return
    setSavingCoEditor(true)
    try {
      const data = await removeCoEditor(proposalId)
      setProposalMeta({ id: data.id, created_by: data.created_by, co_editor_id: data.co_editor_id })
      setCoEditorName("")
      toast({ title: t("plan_draft.toast_success"), description: t("plan_draft.toast_co_editor_removed") })
    } catch (err: any) {
      toast({ title: t("plan_draft.toast_error"), description: err.message || t("plan_draft.toast_co_editor_remove_failed"), variant: "destructive" })
    } finally {
      setSavingCoEditor(false)
    }
  }

  const fetchSuggestions = useCallback(async () => {
    if (!proposalId) return
    setSuggestionsLoading(true)
    try {
      const data = await getVenueSuggestions(proposalId)
      setSuggestions(Array.isArray(data) ? data : [])
    } catch (err) {
      setSuggestions([])
    } finally {
      setSuggestionsLoading(false)
    }
  }, [proposalId])

  const applySuggestion = (s: any) => {
    const newVenues = [
      ...(proposal.recommended_venues || []),
      {
        venue_id: s.venue_id || `suggested-${s.id}`,
        venue_name: s.venue_name,
        why_recommended: s.note ? `${t("plan_draft.suggested_by", { name: s.suggested_by_name })}: ${s.note}` : t("plan_draft.suggested_by", { name: s.suggested_by_name }),
        estimated_cost: 0,
        highlights: []
      }
    ]
    setProposal({ ...proposal, recommended_venues: newVenues })
    toast({ title: t("plan_draft.toast_suggestion_applied_title"), description: t("plan_draft.toast_suggestion_applied_desc", { name: s.venue_name }) })
  }

  const fetchComments = useCallback(async () => {
    if (!proposalId) return
    setCommentsLoading(true)
    try {
      const data = await getComments(proposalId, commentItemRef)
      setComments(Array.isArray(data) ? data : [])
    } catch (err) {
      setComments([])
    } finally {
      setCommentsLoading(false)
    }
  }, [proposalId, commentItemRef])

  const handleAddComment = async () => {
    if (!proposalId || !newComment.trim()) return
    setPostingComment(true)
    try {
      await addComment(proposalId, commentItemRef, newComment.trim())
      setNewComment("")
      await fetchComments()
    } catch (err: any) {
      toast({ title: t("plan_draft.toast_error"), description: err.message || t("plan_draft.toast_comment_failed"), variant: "destructive" })
    } finally {
      setPostingComment(false)
    }
  }

  useEffect(() => {
    fetchSuggestions()
  }, [fetchSuggestions])

  useEffect(() => {
    fetchComments()
  }, [fetchComments])

  const getActivityVisual = (activity: any) => {
    const name = (activity?.activity || "").toLowerCase()
    const venueName = (activity?.venue_name || "").toLowerCase()
    const text = `${name} ${venueName}`
    if (/ăn|uống|bữa|sáng|trưa|tối|tiệc|gala|dinner|lunch|breakfast|buffet|nướng|bbq/.test(text)) {
      return { icon: Utensils, gradient: "from-orange-400 to-amber-500" }
    }
    if (/khách sạn|lưu trú|check.?in|nhận phòng|phòng/.test(text)) {
      return { icon: BedDouble, gradient: "from-indigo-400 to-blue-500" }
    }
    if (/di chuyển|xe|bus|sân bay|máy bay|tàu/.test(text)) {
      return { icon: Bus, gradient: "from-slate-400 to-slate-600" }
    }
    if (/karaoke|nhạc|ca hát|văn nghệ|nhảy/.test(text)) {
      return { icon: Music, gradient: "from-violet-400 to-purple-500" }
    }
    return { icon: Sparkles, gradient: "from-primary to-secondary" }
  }

  const recalculateBudget = (schedule: any) => {
    let newCatering = 0
    let newActivities = 0

    const isCatering = (activityName: string) => {
      const name = (activityName || "").toLowerCase();
      const accented = ["ăn", "uống", "bữa", "sáng", "trưa", "tối", "tiệc", "gala", "dinner", "lunch", "breakfast", "catering", "buffet", "nướng", "bbq"];
      if (accented.some(kw => name.includes(kw))) {
        return true;
      }
      const words = name.split(/\s+/);
      const unaccented = ["an", "uong", "bua", "sang", "trua", "toi", "tiec", "nuong"];
      return unaccented.some(kw => words.includes(kw));
    };

    schedule.forEach((day: any) => {
      day.timeline.forEach((item: any) => {
        const cost = Number(item.estimated_cost) || 0
        if (isCatering(item.activity)) {
          newCatering += cost
        } else {
          newActivities += cost
        }
      });
    });

    const newBudget = {
      ...proposal.budget_breakdown,
      catering: newCatering,
      activities: newActivities
    }

    newBudget.total = (newBudget.venue_rental || 0) + newBudget.catering + newBudget.activities + (newBudget.transportation || 0) + (newBudget.contingency || 0)
    return newBudget
  }

  const handleVenueChange = (index: number, field: string, value: any) => {
    const newVenues = [...proposal.recommended_venues]
    newVenues[index] = { ...newVenues[index], [field]: value }
    setProposal({ ...proposal, recommended_venues: newVenues })
  }

  const addVenue = () => {
    const newVenues = [
      ...proposal.recommended_venues,
      {
        venue_id: `new-venue-${Date.now()}`,
        venue_name: "",
        why_recommended: "",
        estimated_cost: 0,
        highlights: []
      }
    ]
    setProposal({ ...proposal, recommended_venues: newVenues })
  }

  const removeVenue = (index: number) => {
    const newVenues = proposal.recommended_venues.filter((_: any, idx: number) => idx !== index)
    setProposal({ ...proposal, recommended_venues: newVenues })
  }

  const handleTimelineChange = (dayIndex: number, itemIndex: number, field: string, value: any) => {
    const newSchedule = proposal.schedule.map((day: any, dIdx: number) => {
      if (dIdx !== dayIndex) return day
      const newTimeline = day.timeline.map((item: any, iIdx: number) => {
        if (iIdx !== itemIndex) return item
        return { ...item, [field]: value }
      })
      return { ...day, timeline: newTimeline }
    })
    const newBudget = recalculateBudget(newSchedule)
    setProposal({ ...proposal, schedule: newSchedule, budget_breakdown: newBudget })
  }

  const handleVendorChange = (index: number, field: string, value: any) => {
    if (!proposal.estimated_vendors) return;
    const newVendors = [...proposal.estimated_vendors]
    newVendors[index] = { ...newVendors[index], [field]: value }
    setProposal({ ...proposal, estimated_vendors: newVendors })
  }

  const addVendor = () => {
    const newVendors = [
      ...(proposal.estimated_vendors || []),
      {
        type: "",
        estimated_cost: 0,
        notes: ""
      }
    ]
    setProposal({ ...proposal, estimated_vendors: newVendors })
  }

  const removeVendor = (index: number) => {
    if (!proposal.estimated_vendors) return;
    const newVendors = proposal.estimated_vendors.filter((_: any, idx: number) => idx !== index)
    setProposal({ ...proposal, estimated_vendors: newVendors })
  }

  const addTimelineItem = (dayIndex: number) => {
    const newSchedule = proposal.schedule.map((day: any, dIdx: number) => {
      if (dIdx !== dayIndex) return day
      return {
        ...day,
        timeline: [
          ...day.timeline,
          {
            time: "12:00",
            activity: "",
            venue_name: "",
            duration_minutes: 60,
            estimated_cost: 0
          }
        ]
      }
    })
    const newBudget = recalculateBudget(newSchedule)
    setProposal({ ...proposal, schedule: newSchedule, budget_breakdown: newBudget })
  }

  const removeTimelineItem = (dayIndex: number, itemIndex: number) => {
    const newSchedule = proposal.schedule.map((day: any, dIdx: number) => {
      if (dIdx !== dayIndex) return day
      return {
        ...day,
        timeline: day.timeline.filter((_: any, idx: number) => idx !== itemIndex)
      }
    })
    const newBudget = recalculateBudget(newSchedule)
    setProposal({ ...proposal, schedule: newSchedule, budget_breakdown: newBudget })
  }

  const addTimelineDay = () => {
    const nextDayNum = proposal.schedule.length + 1;
    const newSchedule = [
      ...proposal.schedule,
      {
        day: nextDayNum,
        timeline: []
      }
    ]
    setProposal({ ...proposal, schedule: newSchedule })
  }

  const removeTimelineDay = (dayIndex: number) => {
    const newSchedule = proposal.schedule.filter((_: any, idx: number) => idx !== dayIndex)
    // Re-number days
    const renumbered = newSchedule.map((day: any, idx: number) => ({ ...day, day: idx + 1 }))
    const newBudget = recalculateBudget(renumbered)
    setProposal({ ...proposal, schedule: renumbered, budget_breakdown: newBudget })
  }

  const handleToggleChecklistTask = async (sectionIdx: number, taskIdx: number) => {
    if (!canEdit || !proposalId) return
    const key = `${sectionIdx}-${taskIdx}`
    const newDone = !proposal.checklist_progress?.[key]
    const newProgress = { ...(proposal.checklist_progress || {}), [key]: newDone }
    setProposal({ ...proposal, checklist_progress: newProgress })
    try {
      await updateChecklistProgress(proposalId as string, sectionIdx, taskIdx, newDone)
    } catch (err: any) {
      // Revert on failure
      setProposal((prev: any) => ({ ...prev, checklist_progress: { ...prev.checklist_progress, [key]: !newDone } }))
      toast({ title: t("plan_draft.toast_error"), description: t("plan_draft.toast_checklist_save_failed"), variant: "destructive" })
    }
  }

  const handleChecklistChange = (sectionIdx: number, taskIdx: number, value: string) => {
    const newChecklist = proposal.checklist.map((section: any, sIdx: number) => {
      if (sIdx !== sectionIdx) return section;
      const newTasks = [...section.tasks];
      newTasks[taskIdx] = value;
      return { ...section, tasks: newTasks };
    });
    setProposal({ ...proposal, checklist: newChecklist });
  }

  const addChecklistTask = (sectionIdx: number) => {
    const newChecklist = proposal.checklist.map((section: any, sIdx: number) => {
      if (sIdx !== sectionIdx) return section;
      return { ...section, tasks: [...section.tasks, t("plan_draft.new_task_default")] };
    });
    setProposal({ ...proposal, checklist: newChecklist });
  }

  const removeChecklistTask = (sectionIdx: number, taskIdx: number) => {
    const newChecklist = proposal.checklist.map((section: any, sIdx: number) => {
      if (sIdx !== sectionIdx) return section;
      return { ...section, tasks: section.tasks.filter((_: any, idx: number) => idx !== taskIdx) };
    });
    setProposal({ ...proposal, checklist: newChecklist });
  }

  const handleBudgetChange = (field: string, value: number) => {
    const newBudget = { ...proposal.budget_breakdown, [field]: Number(value) || 0 }
    // Recalculate total safely
    newBudget.total = (Number(newBudget.venue_rental) || 0) +
      (Number(newBudget.catering) || 0) +
      (Number(newBudget.activities) || 0) +
      (Number(newBudget.transportation) || 0) +
      (Number(newBudget.contingency) || 0)
    setProposal({ ...proposal, budget_breakdown: newBudget })
  }

  const handleSave = async () => {
    setSaving(true)
    try {
      const res = await updateProposal(proposalId as string, proposal, loadedUpdatedAt || undefined)
      if (res && res.content) {
        setProposal(res.content)
      }
      if (res && res.updated_at) {
        setLoadedUpdatedAt(res.updated_at)
      }
      setUpdateAvailable(null) // we just saved, so we're the most recent version
      setIsEditing(false)

      const hasUnavailable = res.content?.recommended_venues?.some(
        (v: any) => v.ota_available === false
      )

      if (hasUnavailable) {
        toast({
          title: t("plan_draft.toast_hotel_notice_title"),
          description: t("plan_draft.toast_hotel_notice_desc"),
          variant: "destructive"
        })
      } else {
        toast({
          title: t("plan_draft.toast_success"),
          description: t("plan_draft.toast_plan_saved"),
        })
      }
    } catch (err: any) {
      if (err.status === 409) {
        // Someone else saved in the meantime — don't clobber their edit.
        // Keep isEditing/local state intact so nothing is lost; the dialog
        // offers a reload, after which the user can redo their change.
        setShowConflictDialog(true)
      } else {
        toast({
          title: t("plan_draft.toast_error"),
          description: err.message || t("plan_draft.toast_plan_save_failed"),
          variant: "destructive"
        })
      }
    } finally {
      setSaving(false)
    }
  }

  const reloadProposal = useCallback(async () => {
    if (!proposalId) return
    try {
      const data = await getProposal(proposalId)
      if (data.status === "done") {
        setProposal(data.content)
        setProposalInputMatrix(data.input_matrix)
        setProposalMeta({ id: data.id, created_by: data.created_by, co_editor_id: data.co_editor_id })
        setLoadedUpdatedAt(data.updated_at)
        if (data.co_editor_id) {
          setCoEditorName(data.co_editor_email || data.co_editor_id)
        }
      }
    } catch {
      toast({
        title: t("plan_draft.toast_error"),
        description: t("plan_draft.error_load_failed"),
        variant: "destructive"
      })
    } finally {
      setUpdateAvailable(null)
      setShowConflictDialog(false)
    }
  }, [proposalId, t, toast])

  if (loading) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center gap-5 relative">
        <div className="fixed inset-0 -z-10 bg-background">
          <div className="absolute top-1/4 left-1/3 w-[600px] h-[500px] bg-primary/5 rounded-full blur-3xl" />
          <div className="absolute bottom-1/4 right-1/4 w-[400px] h-[400px] bg-secondary/5 rounded-full blur-3xl" />
        </div>
        <div className="relative">
          <div className="h-20 w-20 rounded-3xl glass border border-white/10 flex items-center justify-center shadow-2xl shadow-primary/20">
            <Loader2 className="h-10 w-10 text-primary animate-spin" />
          </div>
        </div>
        <div className="text-center">
          <h2 className="text-2xl font-heading font-black mb-2">{t("plan_draft.loading_title")}</h2>
          <p className="text-muted-foreground">{t("plan_draft.loading_desc")}</p>
        </div>
        <div className="flex gap-1.5">
          {[0, 1, 2].map(i => <div key={i} className="h-2 w-2 rounded-full bg-primary animate-bounce" style={{ animationDelay: `${i * 0.15}s` }} />)}
        </div>
      </div>
    )
  }

  if (error || !proposal) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center text-center px-4">
        <div className="h-20 w-20 rounded-3xl glass border border-red-500/20 flex items-center justify-center mb-6 shadow-xl shadow-red-500/10">
          <span className="text-4xl">⚠️</span>
        </div>
        <h2 className="text-2xl font-heading font-black text-red-400 mb-2">{t("plan_draft.error_title")}</h2>
        <p className="text-muted-foreground">{error || t("plan_draft.error_not_found")}</p>
      </div>
    )
  }

  return (
    <>
      {/* Ambient BG */}
      <div className="fixed inset-0 -z-10 bg-background">
        <div className="absolute top-0 left-1/3 w-[600px] h-[500px] bg-primary/5 rounded-full blur-3xl pointer-events-none" />
        <div className="absolute bottom-0 right-1/4 w-[500px] h-[400px] bg-secondary/5 rounded-full blur-3xl pointer-events-none" />
      </div>

      <div className="container mx-auto py-8 px-4">
        {/* ─── New-changes-available banner ─── */}
        {updateAvailable && (
          <div className="mb-4 flex items-center justify-between gap-4 rounded-lg border border-primary/30 bg-primary/10 px-4 py-3 text-sm">
            <span>{t("plan_draft.update_available_banner", { name: updateAvailable.updated_by_name })}</span>
            <Button size="sm" variant="outline" onClick={reloadProposal} className="shrink-0">
              {t("plan_draft.update_available_reload")}
            </Button>
          </div>
        )}

        {/* ─── Title + Actions ─── */}
        <div className="flex flex-col md:flex-row justify-between items-start md:items-center mb-8 gap-4">
          <div>
            <p className="text-sm font-semibold text-primary mb-1 uppercase tracking-wider">{t("plan_draft.eyebrow")}</p>
            {isEditing ? (
              <Input className="text-3xl font-heading font-black h-12 w-[400px] bg-background/50 border-white/10" value={proposal.title} onChange={(e) => setProposal({ ...proposal, title: e.target.value })} />
            ) : (
              <h1 className="text-3xl font-heading font-black">{proposal.title}</h1>
            )}
          </div>
          <div className="flex flex-col gap-3 items-end">
            <PresenceBar
              connected={connected}
              presence={presence}
              currentUserId={user?.id ?? ""}
            />
            <div className="flex gap-2">
              {canEdit && (
                isEditing ? (
                  <>
                    <Button variant="outline" onClick={() => setIsEditing(false)} className="dark:border-white/10 dark:hover:bg-white/10">{t("plan_draft.cancel")}</Button>
                    <Button onClick={handleSave} disabled={saving} className="bg-primary text-primary-foreground hover:bg-primary/90 shadow-lg shadow-primary/20">
                      {saving ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Save className="w-4 h-4 mr-2" />} {t("plan_draft.save")}
                    </Button>
                  </>
                ) : (
                  <Button variant="outline" onClick={() => setIsEditing(true)} className="dark:border-white/10 dark:hover:bg-white/10">{t("plan_draft.edit")}</Button>
                )
              )}
              {canEdit && (
                <Button onClick={handleShare} className="bg-emerald-500 hover:bg-emerald-600 text-white shadow-lg shadow-emerald-500/20">
                  <Share2 className="w-4 h-4 mr-2" />{t("plan_draft.share")}
                </Button>
              )}
              <div className="flex flex-col items-end">
                <div className="flex gap-2">
                  <Button onClick={() => handleExport("pdf")} variant="outline" className="dark:border-white/10 dark:hover:bg-white/10">
                    <Download className="w-4 h-4 mr-2" /> {t("plan_draft.export_pdf")}
                  </Button>
                  <Button onClick={() => handleExport("xlsx")} variant="outline" className="dark:border-white/10 dark:hover:bg-white/10">
                    <Download className="w-4 h-4 mr-2" /> {t("plan_draft.export_xlsx")}
                  </Button>
                </div>
                {user && user.export_count !== undefined && (
                  <span className="text-[13px] text-muted-foreground mt-1 mr-1">{t("plan_draft.export_count", { count: user.export_count })}</span>
                )}
              </div>
            </div>
          </div>
        </div>

        {/* ─── Co-editor Panel ─── */}
        {isCreator && (
          <div className="mb-6 p-4 glass border border-white/10 rounded-2xl flex flex-wrap items-center gap-3">
            <UserPlus className="w-4 h-4 text-primary" />
            <span className="text-sm font-semibold">{t("plan_draft.co_editor_label")}</span>
            {proposalMeta?.co_editor_id ? (
              <span className="flex items-center gap-2 text-sm bg-primary/10 text-primary border border-primary/20 px-3 py-1 rounded-full">
                <span className="font-medium">{coEditorName || t("plan_draft.co_editor_fallback")}</span>
                <button onClick={handleRemoveCoEditor} disabled={savingCoEditor} className="hover:text-red-400 transition-colors" title={t("plan_draft.co_editor_remove_title")}>
                  <X className="w-3 h-3" />
                </button>
              </span>
            ) : (
              <>
                <Input
                  className="h-8 w-64 bg-background/50 border-white/10"
                  placeholder={t("plan_draft.co_editor_email_placeholder")}
                  value={coEditorEmail}
                  onChange={(e) => setCoEditorEmail(e.target.value)}
                />
                <Button size="sm" onClick={handleSetCoEditor} disabled={savingCoEditor || !coEditorEmail.trim()} className="h-8">
                  {savingCoEditor ? <Loader2 className="w-4 h-4 animate-spin" /> : t("plan_draft.add")}
                </Button>
              </>
            )}
            <span className="text-xs text-muted-foreground">{t("plan_draft.co_editor_note")}</span>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
          <div className="lg:col-span-3 min-w-0">
            <div className="glass border border-white/10 rounded-2xl shadow-xl h-full overflow-hidden">
              <Tabs defaultValue="venues" className="w-full" onValueChange={handleTabChange}>
                <div className="border-b border-white/5 px-4 py-2 bg-white/5 overflow-x-auto scrollbar-hide">
                  <TabsList className="bg-transparent inline-flex whitespace-nowrap gap-1 h-auto p-1">
                    <TabsTrigger value="venues" className="rounded-lg data-[state=active]:bg-primary data-[state=active]:text-primary-foreground data-[state=active]:shadow-lg text-muted-foreground hover:text-foreground transition-all">{t("plan_draft.tab_venues")}</TabsTrigger>
                    <TabsTrigger value="timeline" className="rounded-lg data-[state=active]:bg-primary data-[state=active]:text-primary-foreground data-[state=active]:shadow-lg text-muted-foreground hover:text-foreground transition-all">{t("plan_draft.tab_timeline")}</TabsTrigger>
                    <TabsTrigger value="vendors" className="rounded-lg data-[state=active]:bg-primary data-[state=active]:text-primary-foreground data-[state=active]:shadow-lg text-muted-foreground hover:text-foreground transition-all">{t("plan_draft.tab_vendors")}</TabsTrigger>
                    <TabsTrigger value="budget" className="rounded-lg data-[state=active]:bg-primary data-[state=active]:text-primary-foreground data-[state=active]:shadow-lg text-muted-foreground hover:text-foreground transition-all">{t("plan_draft.tab_budget")}</TabsTrigger>
                    <TabsTrigger value="checklist" className="rounded-lg data-[state=active]:bg-primary data-[state=active]:text-primary-foreground data-[state=active]:shadow-lg text-muted-foreground hover:text-foreground transition-all">{t("plan_draft.tab_checklist")}</TabsTrigger>
                    <TabsTrigger value="suggestions" className="rounded-lg data-[state=active]:bg-primary data-[state=active]:text-primary-foreground data-[state=active]:shadow-lg text-muted-foreground hover:text-foreground transition-all">
                      {t("plan_draft.tab_suggestions")}
                      {suggestions.length > 0 && <span className="ml-1.5 text-xs bg-white text-primary rounded-full px-1.5 font-bold">{suggestions.length}</span>}
                    </TabsTrigger>
                    <TabsTrigger value="comments" className="rounded-lg data-[state=active]:bg-primary data-[state=active]:text-primary-foreground data-[state=active]:shadow-lg text-muted-foreground hover:text-foreground transition-all">
                      {t("plan_draft.tab_comments")}
                    </TabsTrigger>
                    <TabsTrigger value="votes" className="rounded-lg ml-4 data-[state=active]:bg-secondary data-[state=active]:text-secondary-foreground data-[state=active]:shadow-lg bg-secondary/10 text-secondary font-semibold transition-all">
                      {t("plan_draft.tab_votes")}
                    </TabsTrigger>
                  </TabsList>
                </div>

                <div className="p-4">
                  {/* VENUES */}
                  <TabsContent value="venues" className="mt-0 outline-none">
                    <div className="rounded-md border">
                      <Table>
                        <TableHeader className="bg-slate-50 dark:bg-slate-900">
                          <TableRow>
                            <TableHead className="w-[250px]">{t("plan_draft.col_venue_name")}</TableHead>
                            <TableHead className="w-[150px]">{t("plan_draft.col_cost")}</TableHead>
                            <TableHead>{t("plan_draft.col_address")}</TableHead>
                            {isEditing && <TableHead className="w-[100px] text-center">{t("plan_draft.col_action")}</TableHead>}
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {proposal.recommended_venues.map((venue: any, idx: number) => (
                            <TableRow key={idx}>
                              <TableCell>
                                <div className="space-y-1">
                                  {isEditing ? (
                                    <Input value={venue.venue_name} onChange={(e) => handleVenueChange(idx, 'venue_name', e.target.value)} />
                                  ) : venue.venue_id && !venue.not_in_database ? (
                                    <Link href={`/venue/${venue.venue_id}`} target="_blank" className="text-primary hover:underline font-medium block">
                                      {venue.venue_name}
                                    </Link>
                                  ) : (
                                    // AI đề xuất địa điểm này ngoài dữ liệu hệ thống (không có
                                    // venue_id thật) — không có trang chi tiết để dẫn tới, nên
                                    // hiển thị tên tĩnh thay vì link "/venue/undefined" hỏng.
                                    <span className="font-medium block">{venue.venue_name}</span>
                                  )}

                                  {venue.not_in_database && (
                                    <div className="flex flex-wrap items-center gap-2 mt-1.5">
                                      <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-amber-100 text-amber-800 border border-amber-200">
                                        {t("plan_draft.not_in_database")}
                                      </span>
                                      {venue.google_search_link && (
                                        <a href={venue.google_search_link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium text-slate-700 bg-slate-200 hover:bg-slate-300 transition-colors shadow-sm border border-slate-300">
                                          {t("plan_draft.find_on_google")} <Search className="w-3 h-3" />
                                        </a>
                                      )}
                                    </div>
                                  )}

                                  {venue.ota_supported && (
                                    <div className="flex flex-wrap items-center gap-2 mt-1.5">
                                      {venue.ota_available === undefined ? (
                                        <>
                                          <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-slate-100 text-slate-600 border border-slate-200">
                                            {t("plan_draft.self_contact_booking")}
                                          </span>
                                          {venue.google_search_link && (
                                            <a href={venue.google_search_link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium text-slate-700 bg-slate-200 hover:bg-slate-300 transition-colors shadow-sm border border-slate-300">
                                              {t("plan_draft.find_on_google")} <Search className="w-3 h-3" />
                                            </a>
                                          )}
                                        </>
                                      ) : venue.ota_available ? (
                                        <>
                                          <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-emerald-100 text-emerald-800 border border-emerald-200">
                                            {t("plan_draft.room_available")}
                                          </span>
                                          {venue.ota_price && (
                                            <span
                                              className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-blue-50 text-blue-700 border border-blue-200 cursor-help"
                                              title={t("plan_draft.ota_price_tooltip")}
                                            >
                                              {t("plan_draft.ota_price_label", { price: venue.ota_price.toLocaleString() })}
                                            </span>
                                          )}
                                          {venue.booking_link && (
                                            <a href={venue.booking_link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-bold text-white bg-[#003580] hover:bg-[#00224f] transition-colors shadow-sm">
                                              {t("plan_draft.book_via_booking")} <ArrowRight className="w-3 h-3" />
                                            </a>
                                          )}
                                        </>
                                      ) : (
                                        <>
                                          <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-rose-100 text-rose-800 border border-rose-200">
                                            {t("plan_draft.room_unavailable_booking")}
                                          </span>
                                          {venue.google_search_link && (
                                            <a href={venue.google_search_link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium text-slate-700 bg-slate-200 hover:bg-slate-300 transition-colors shadow-sm border border-slate-300">
                                              {t("plan_draft.contact_directly_google")} <Search className="w-3 h-3" />
                                            </a>
                                          )}
                                        </>
                                      )}
                                    </div>
                                  )}
                                </div>
                              </TableCell>
                              <TableCell>{isEditing ? <Input value={venue.price_note || venue.estimated_cost} onChange={(e) => handleVenueChange(idx, 'price_note', e.target.value)} /> : (venue.price_note || (venue.estimated_cost ? venue.estimated_cost.toLocaleString() + ' VNĐ' : '-'))}</TableCell>
                              <TableCell>{isEditing ? <Input value={venue.address || ''} onChange={(e) => handleVenueChange(idx, 'address', e.target.value)} /> : (venue.address || t("plan_draft.address_updating"))}</TableCell>
                              {isEditing && (
                                <TableCell className="text-center">
                                  <Button variant="destructive" size="sm" onClick={() => removeVenue(idx)}>{t("plan_draft.delete")}</Button>
                                </TableCell>
                              )}
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                    <div className="text-[11px] text-muted-foreground italic mt-3">
                      {t("plan_draft.ota_footnote")}
                    </div>
                    {isEditing && (
                      <div className="mt-4">
                        <Button variant="outline" onClick={addVenue}>{t("plan_draft.add_recommended_venue")}</Button>
                      </div>
                    )}
                  </TabsContent>

                  {/* TIMELINE */}
                  <TabsContent value="timeline" className="mt-0 outline-none">
                    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                      <div className="lg:col-span-2">
                        {proposal.schedule.map((day: any, dIdx: number) => (
                          <div key={dIdx} className="mb-8">
                            <div className="flex items-center justify-between mb-4">
                              <h3 className="font-semibold text-lg text-primary">{t("plan_draft.day_n", { n: day.day })}</h3>
                              {isEditing && (
                                <Button variant="destructive" size="sm" onClick={() => removeTimelineDay(dIdx)}>{t("plan_draft.delete_day")}</Button>
                              )}
                            </div>
                            <div className="rounded-md border">
                              <Table>
                                <TableHeader className="bg-slate-50 dark:bg-slate-900">
                                  <TableRow>
                                    <TableHead className="w-[120px]">{t("plan_draft.col_time")}</TableHead>
                                    <TableHead>{t("plan_draft.col_activity")}</TableHead>
                                    <TableHead>{t("plan_draft.tab_venues")}</TableHead>
                                    <TableHead className="w-[120px]">{t("plan_draft.col_duration")}</TableHead>
                                    <TableHead className="w-[150px]">{t("plan_draft.col_cost")}</TableHead>
                                    {isEditing && <TableHead className="w-[100px] text-center">{t("plan_draft.col_action")}</TableHead>}
                                  </TableRow>
                                </TableHeader>
                                <TableBody>
                                  {day.timeline.map((item: any, iIdx: number) => (
                                    <TableRow key={iIdx}>
                                      <TableCell>{isEditing ? <Input value={item.time} onChange={(e) => handleTimelineChange(dIdx, iIdx, 'time', e.target.value)} /> : item.time}</TableCell>
                                      <TableCell>
                                        {isEditing ? (
                                          <Input value={item.activity} onChange={(e) => handleTimelineChange(dIdx, iIdx, 'activity', e.target.value)} />
                                        ) : (
                                          <button
                                            onClick={() => (item.description || item.tips) ? setSelectedActivity({ ...item, dayLabel: t("plan_draft.day_n", { n: day.day }) }) : null}
                                            className={`text-left font-medium text-sm ${item.description || item.tips ? 'text-primary hover:underline cursor-pointer' : 'cursor-default'}`}
                                          >
                                            {item.activity}
                                            {(item.description || item.tips) && <Info className="inline h-3 w-3 ml-1 opacity-60" />}
                                          </button>
                                        )}
                                      </TableCell>
                                      <TableCell>
                                        {isEditing ? (
                                          <Input value={item.venue_name || ""} onChange={(e) => handleTimelineChange(dIdx, iIdx, 'venue_name', e.target.value)} />
                                        ) : (
                                          (() => {
                                            // Prefer the item's own venue_id/map_link (set directly on
                                            // every schedule entry now, not just the hotel) — older
                                            // proposals generated before this existed fall back to
                                            // matching against recommended_venues (which only ever
                                            // covered the hotel), then to a Google Maps/search link.
                                            const matchingVenue = proposal.recommended_venues.find((v: any) => v.venue_name === item.venue_name);
                                            const venueId = item.venue_id || (matchingVenue && !matchingVenue.not_in_database ? matchingVenue.venue_id : null);
                                            const externalLink = item.map_link || matchingVenue?.google_search_link;
                                            if (venueId) {
                                              return (
                                                <Link href={`/venue/${venueId}`} target="_blank" className="text-primary hover:underline font-medium">
                                                  {item.venue_name}
                                                </Link>
                                              );
                                            }
                                            if (externalLink) {
                                              return (
                                                <a href={externalLink} target="_blank" rel="noopener noreferrer" className="text-primary hover:underline font-medium">
                                                  {item.venue_name}
                                                </a>
                                              );
                                            }
                                            return item.venue_name || "-";
                                          })()
                                        )}
                                      </TableCell>
                                      <TableCell>{isEditing ? <Input type="number" value={item.duration_minutes} onChange={(e) => handleTimelineChange(dIdx, iIdx, 'duration_minutes', Number(e.target.value))} /> : t("plan_draft.minutes", { n: item.duration_minutes })}</TableCell>
                                      <TableCell>{isEditing ? <Input value={item.price_note || item.estimated_cost} onChange={(e) => handleTimelineChange(dIdx, iIdx, 'price_note', e.target.value)} /> : (item.price_note || (item.estimated_cost ? item.estimated_cost.toLocaleString() + ' VNĐ' : '-'))}</TableCell>
                                      {isEditing && (
                                        <TableCell className="text-center">
                                          <Button variant="destructive" size="sm" onClick={() => removeTimelineItem(dIdx, iIdx)}>{t("plan_draft.delete")}</Button>
                                        </TableCell>
                                      )}
                                    </TableRow>
                                  ))}
                                </TableBody>
                              </Table>
                            </div>
                            {isEditing && (
                              <div className="mt-4">
                                <Button variant="outline" onClick={() => addTimelineItem(dIdx)}>{t("plan_draft.add_activity")}</Button>
                              </div>
                            )}
                          </div>
                        ))}
                        {isEditing && (
                          <div className="mt-4 border-t pt-4">
                            <Button onClick={addTimelineDay}>{t("plan_draft.add_new_day")}</Button>
                          </div>
                        )}
                      </div>
                  {/* EXPLORER SIDEBAR */}
                      <div className="lg:col-span-1 hidden md:block">
                        <div className="sticky top-24 glass border border-white/10 rounded-2xl p-5 shadow-xl h-[calc(100vh-120px)] flex flex-col">
                          <h3 className="font-semibold text-[15px] mb-3 flex items-center gap-2 flex-shrink-0">
                            <Search className="h-4 w-4 text-primary" /> {t("plan_draft.explore_venues")}
                          </h3>

                          <div className="flex-shrink-0 space-y-3 mb-4">
                            <div className="relative">
                              <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-gray-500" />
                              <Input
                                placeholder={t("plan_draft.explore_search_placeholder")}
                                className="pl-9 bg-white"
                                value={explorerQuery}
                                onChange={(e) => setExplorerQuery(e.target.value)}
                              />
                            </div>
                            <div className="flex gap-2 overflow-x-auto pb-1 scrollbar-hide">
                              {["all", "resort", "restaurant", "activity", "entertainment"].map(cat => (
                                <button
                                  key={cat}
                                  onClick={() => setExplorerCategory(cat)}
                                  className={`whitespace-nowrap px-3 py-1.5 rounded-full text-[11px] font-medium transition-colors ${explorerCategory === cat
                                    ? "bg-primary text-primary-foreground shadow-sm"
                                    : "bg-white border text-gray-600 hover:bg-gray-100"
                                    }`}
                                >
                                  {t(`plan_draft.category_${cat}`)}
                                </button>
                              ))}
                            </div>
                          </div>

                          <div className="flex-1 overflow-y-auto space-y-3 pr-1 scrollbar-thin">
                            {explorerLoading ? (
                              <div className="flex flex-col items-center justify-center py-8 text-gray-400">
                                <Loader2 className="h-6 w-6 animate-spin mb-2 text-primary" />
                                <span className="text-xs">{t("plan_draft.searching")}</span>
                              </div>
                            ) : displaySuggestions.length > 0 ? (
                              <>
                                <div className="text-[11px] font-semibold text-gray-500 mb-1 flex items-center gap-1.5 px-0.5">
                                  <Sparkles className="h-3.5 w-3.5 text-amber-500 flex-shrink-0" />
                                  <span>
                                    {explorerQuery.trim().length > 0
                                      ? t("plan_draft.search_results_title")
                                      : t("plan_draft.recommended_venues_city", { city: proposalInputMatrix?.city || "" })}
                                  </span>
                                </div>
                                {displaySuggestions.map((venue: any, idx: number) => {
                                  return (
                                    <div key={idx} className="bg-white dark:bg-slate-950 p-3.5 rounded-lg border border-gray-200/60 shadow-sm transition-all hover:border-primary/30 group">
                                      <div className="flex items-start justify-between gap-2 mb-1">
                                        {venue.venue_id ? (
                                          <Link href={`/venue/${venue.venue_id}`} target="_blank" className="font-semibold text-primary hover:underline text-[13px] line-clamp-2 leading-snug">
                                            {venue.name}
                                          </Link>
                                        ) : venue.map_link ? (
                                          <a href={venue.map_link} target="_blank" rel="noopener noreferrer" className="font-semibold text-primary hover:underline text-[13px] line-clamp-2 leading-snug">
                                            {venue.name}
                                          </a>
                                        ) : (
                                          <div className="font-semibold text-gray-900 text-[13px] line-clamp-2 leading-snug">{venue.name}</div>
                                        )}
                                        <button
                                          onClick={() => handleCopyVenueName(venue.name)}
                                          className="text-gray-400 hover:text-primary transition-colors flex-shrink-0 bg-gray-50 hover:bg-blue-50 p-1.5 rounded"
                                          title={t("plan_draft.copy_venue_name_title")}
                                        >
                                          <Copy className="h-3.5 w-3.5" />
                                        </button>
                                      </div>

                                      {venue.price_note && (
                                        <div className="text-[11px] text-green-600 font-bold mb-1.5 flex items-center gap-1">
                                          <Banknote className="h-3 w-3" />
                                          {venue.price_note}
                                        </div>
                                      )}

                                      <p className="text-[11px] text-gray-500 line-clamp-2 leading-relaxed mb-2">{venue.description}</p>

                                      <div className="flex flex-wrap gap-1">
                                        {venue.type && (
                                          <span className="text-[9px] font-medium bg-blue-50 text-blue-600 px-1.5 py-0.5 rounded">
                                            {venue.type}
                                          </span>
                                        )}
                                        {venue.rating && (
                                          <span className="text-[9px] font-medium bg-yellow-50 text-yellow-700 px-1.5 py-0.5 rounded">
                                            ★ {venue.rating}
                                          </span>
                                        )}
                                        {venue.highlights?.slice(0, 2).map((h: string, i: number) => (
                                          <span key={i} className="text-[9px] font-medium bg-gray-100 text-gray-600 px-1.5 py-0.5 rounded">
                                            {h}
                                          </span>
                                        ))}
                                      </div>
                                    </div>
                                  )
                                })}
                              </>
                            ) : (
                              <div className="py-8 text-center text-gray-400">
                                <Sparkles className="h-7 w-7 mx-auto mb-2 text-amber-400 opacity-60" />
                                <p className="text-xs px-2">{t("plan_draft.no_venues_found_fallback")}</p>
                              </div>
                            )}
                          </div>
                        </div>
                      </div>
                    </div>
                  </TabsContent>

                  {/* VENDORS */}
                  <TabsContent value="vendors" className="mt-0 outline-none">
                    <div className="rounded-md border">
                      <Table>
                        <TableHeader className="bg-slate-50 dark:bg-slate-900">
                          <TableRow>
                            <TableHead className="w-[300px]">{t("plan_draft.col_vendor_type")}</TableHead>
                            <TableHead className="w-[200px]">{t("plan_draft.col_estimated_cost_vnd")}</TableHead>
                            <TableHead>{t("plan_draft.col_notes")}</TableHead>
                            {isEditing && <TableHead className="w-[100px] text-center">{t("plan_draft.col_action")}</TableHead>}
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {proposal.estimated_vendors && proposal.estimated_vendors.map((vendor: any, idx: number) => (
                            <TableRow key={idx}>
                              <TableCell>
                                {isEditing ? (
                                  <Input value={vendor.type} onChange={(e) => handleVendorChange(idx, 'type', e.target.value)} placeholder={t("plan_draft.vendor_type_placeholder")} />
                                ) : (
                                  <span className="font-medium text-slate-800 dark:text-slate-200">{vendor.type}</span>
                                )}
                              </TableCell>
                              <TableCell>
                                {isEditing ? (
                                  <Input type="number" value={vendor.estimated_cost} onChange={(e) => handleVendorChange(idx, 'estimated_cost', Number(e.target.value))} />
                                ) : (
                                  <span className="text-green-600 font-medium">{vendor.estimated_cost?.toLocaleString()}</span>
                                )}
                              </TableCell>
                              <TableCell>
                                {isEditing ? (
                                  <Input value={vendor.notes} onChange={(e) => handleVendorChange(idx, 'notes', e.target.value)} placeholder={t("plan_draft.vendor_notes_placeholder")} />
                                ) : (
                                  <span className="text-slate-600 dark:text-slate-400">{vendor.notes}</span>
                                )}
                              </TableCell>
                              {isEditing && (
                                <TableCell className="text-center">
                                  <Button variant="destructive" size="sm" onClick={() => removeVendor(idx)}>{t("plan_draft.delete")}</Button>
                                </TableCell>
                              )}
                            </TableRow>
                          ))}
                          {(!proposal.estimated_vendors || proposal.estimated_vendors.length === 0) && !isEditing && (
                            <TableRow>
                              <TableCell colSpan={3} className="text-center py-8 text-slate-500">
                                {t("plan_draft.no_vendors")}
                              </TableCell>
                            </TableRow>
                          )}
                        </TableBody>
                      </Table>
                    </div>
                    {isEditing && (
                      <div className="mt-4">
                        <Button variant="outline" onClick={addVendor}>
                          <Briefcase className="w-4 h-4 mr-2" /> {t("plan_draft.add_vendor")}
                        </Button>
                      </div>
                    )}
                  </TabsContent>

                  {/* BUDGET */}
                  <TabsContent value="budget" className="mt-0 outline-none">
                    <div className="rounded-md border max-w-2xl">
                      <Table>
                        <TableHeader className="bg-slate-50 dark:bg-slate-900">
                          <TableRow>
                            <TableHead>{t("plan_draft.col_category")}</TableHead>
                            <TableHead className="w-[200px] text-right">{t("plan_draft.col_amount_vnd")}</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          <TableRow><TableCell>{t("plan_draft.budget_venue_rental")}</TableCell><TableCell className="text-right">{isEditing ? <Input type="number" value={proposal.budget_breakdown.venue_rental} onChange={(e) => handleBudgetChange('venue_rental', Number(e.target.value))} className="text-right" /> : <span className="font-medium">{proposal.budget_breakdown.venue_rental?.toLocaleString()}</span>}</TableCell></TableRow>
                          <TableRow><TableCell>{t("plan_draft.budget_catering")}</TableCell><TableCell className="text-right">{isEditing ? <Input type="number" value={proposal.budget_breakdown.catering} onChange={(e) => handleBudgetChange('catering', Number(e.target.value))} className="text-right" /> : <span className="font-medium">{proposal.budget_breakdown.catering?.toLocaleString()}</span>}</TableCell></TableRow>
                          <TableRow><TableCell>{t("plan_draft.budget_activities")}</TableCell><TableCell className="text-right">{isEditing ? <Input type="number" value={proposal.budget_breakdown.activities} onChange={(e) => handleBudgetChange('activities', Number(e.target.value))} className="text-right" /> : <span className="font-medium">{proposal.budget_breakdown.activities?.toLocaleString()}</span>}</TableCell></TableRow>
                          <TableRow><TableCell>{t("plan_draft.budget_transportation")}</TableCell><TableCell className="text-right">{isEditing ? <Input type="number" value={proposal.budget_breakdown.transportation} onChange={(e) => handleBudgetChange('transportation', Number(e.target.value))} className="text-right" /> : <span className="font-medium">{proposal.budget_breakdown.transportation?.toLocaleString()}</span>}</TableCell></TableRow>
                          <TableRow><TableCell>{t("plan_draft.budget_contingency")}</TableCell><TableCell className="text-right">{isEditing ? <Input type="number" value={proposal.budget_breakdown.contingency} onChange={(e) => handleBudgetChange('contingency', Number(e.target.value))} className="text-right" /> : <span className="font-medium">{proposal.budget_breakdown.contingency?.toLocaleString()}</span>}</TableCell></TableRow>
                          <TableRow className="bg-blue-50 dark:bg-blue-900/20"><TableCell className="font-bold text-primary">{t("plan_draft.budget_total")}</TableCell><TableCell className="text-right font-bold text-primary">{proposal.budget_breakdown.total.toLocaleString()}</TableCell></TableRow>
                        </TableBody>
                      </Table>
                    </div>
                  </TabsContent>

                  {/* CHECKLIST */}
                  <TabsContent value="checklist" className="mt-0 outline-none">
                    <div className="rounded-md border">
                      <Table>
                        <TableHeader className="bg-slate-50 dark:bg-slate-900">
                          <TableRow>
                            <TableHead className="w-[200px]">{t("plan_draft.col_time")}</TableHead>
                            <TableHead>{t("plan_draft.col_tasks")}</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {proposal.checklist.map((section: any, idx: number) => (
                            <TableRow key={idx}>
                              <TableCell className="font-medium align-top pt-4">{section.timeframe}</TableCell>
                              <TableCell>
                                <ul className="space-y-2 py-2">
                                  {section.tasks.map((task: string, tIdx: number) => {
                                    const done = !!proposal.checklist_progress?.[`${idx}-${tIdx}`]
                                    return (
                                      <li key={tIdx} className="flex items-center gap-2">
                                        <input
                                          type="checkbox"
                                          className="w-4 h-4 rounded border-gray-300 text-primary focus:ring-primary cursor-pointer disabled:cursor-not-allowed"
                                          checked={done}
                                          disabled={isEditing || !canEdit}
                                          onChange={() => handleToggleChecklistTask(idx, tIdx)}
                                        />
                                        {isEditing ? (
                                          <>
                                            <Input value={task} className="border-transparent hover:border-input focus:border-input bg-transparent h-8" onChange={(e) => handleChecklistChange(idx, tIdx, e.target.value)} />
                                            <Button variant="destructive" size="sm" onClick={() => removeChecklistTask(idx, tIdx)}>{t("plan_draft.delete")}</Button>
                                          </>
                                        ) : (
                                          <span className={`flex-1 px-3 py-1.5 text-sm ${done ? "line-through text-muted-foreground" : ""}`}>{task}</span>
                                        )}
                                      </li>
                                    )
                                  })}
                                </ul>
                                {isEditing && (
                                  <div className="mt-2">
                                    <Button variant="outline" size="sm" onClick={() => addChecklistTask(idx)}>{t("plan_draft.add_task")}</Button>
                                  </div>
                                )}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  </TabsContent>

                  {/* VENUE SUGGESTIONS FROM GROUP */}
                  <TabsContent value="suggestions" className="mt-0 outline-none">
                    <p className="text-sm text-gray-500 mb-4">{t("plan_draft.suggestions_desc")}</p>
                    {suggestionsLoading ? (
                      <div className="flex justify-center py-12"><Loader2 className="w-6 h-6 animate-spin text-primary" /></div>
                    ) : suggestions.length === 0 ? (
                      <div className="text-center py-12 text-gray-500 border rounded-lg bg-slate-50">{t("plan_draft.no_suggestions")}</div>
                    ) : (
                      <div className="grid gap-3 sm:grid-cols-2">
                        {suggestions.map((s: any) => (
                          <div key={s.id} className="border rounded-xl p-4 bg-white shadow-sm">
                            <div className="flex justify-between items-start gap-2">
                              <div>
                                <h4 className="font-bold">{s.venue_name}</h4>
                                <p className="text-xs text-gray-500">{t("plan_draft.suggested_by", { name: s.suggested_by_name })}</p>
                              </div>
                              <span className="flex items-center gap-1 text-sm font-semibold text-primary bg-blue-50 px-2 py-1 rounded-full">
                                <ThumbsUp className="w-3 h-3" /> {s.vote_count}
                              </span>
                            </div>
                            {s.note && <p className="text-sm text-gray-600 mt-2">{s.note}</p>}
                            {canEdit && (
                              <Button size="sm" variant="outline" className="mt-3" onClick={() => applySuggestion(s)}>
                                {t("plan_draft.apply_to_plan")}
                              </Button>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </TabsContent>

                  {/* COMMENTS PER ITEM */}
                  <TabsContent value="comments" className="mt-0 outline-none">
                    <div className="flex items-center gap-2 mb-4">
                      <span className="text-sm font-medium">{t("plan_draft.comment_section_label")}</span>
                      <select
                        className="flex h-9 rounded-md border border-input bg-background px-3 py-1 text-sm"
                        value={commentItemRef}
                        onChange={(e) => setCommentItemRef(e.target.value)}
                      >
                        <option value="general">{t("plan_draft.comment_section_general")}</option>
                        <option value="venues">{t("plan_draft.comment_section_venues")}</option>
                        <option value="timeline">{t("plan_draft.comment_section_timeline")}</option>
                        <option value="budget">{t("plan_draft.comment_section_budget")}</option>
                        <option value="checklist">{t("plan_draft.comment_section_checklist")}</option>
                      </select>
                    </div>

                    <div className="space-y-3 mb-4 max-h-96 overflow-y-auto">
                      {commentsLoading ? (
                        <div className="flex justify-center py-8"><Loader2 className="w-5 h-5 animate-spin text-primary" /></div>
                      ) : comments.length === 0 ? (
                        <div className="text-center py-8 text-gray-500 border rounded-lg bg-slate-50">{t("plan_draft.no_comments")}</div>
                      ) : (
                        comments.map((c: any) => (
                          <div key={c.id} className="border rounded-lg p-3 bg-white shadow-sm">
                            <div className="flex justify-between text-xs text-gray-500 mb-1">
                              <span className="font-semibold text-gray-700">{c.author_name}</span>
                              <span>{new Date(c.created_at).toLocaleString("vi-VN")}</span>
                            </div>
                            <p className="text-sm">{c.content}</p>
                          </div>
                        ))
                      )}
                    </div>

                    <div className="flex gap-2">
                      <Input
                        placeholder={t("plan_draft.comment_placeholder")}
                        value={newComment}
                        onChange={(e) => setNewComment(e.target.value)}
                        onKeyDown={(e) => { if (e.key === "Enter") handleAddComment() }}
                      />
                      <Button onClick={handleAddComment} disabled={postingComment || !newComment.trim()}>
                        {postingComment ? <Loader2 className="w-4 h-4 animate-spin" /> : t("plan_draft.send")}
                      </Button>
                    </div>
                  </TabsContent>

                  {/* VOTES & RSVP */}
                  <TabsContent value="votes" className="mt-0 outline-none">
                    <div className="mb-6 space-y-4">
                      {canEdit && (
                        <div className="grid md:grid-cols-2 gap-4 mb-6">
                          <div className="p-4 bg-green-50 border border-green-200 rounded-lg flex flex-col justify-between">
                            <div>
                              <h3 className="font-bold text-sm mb-2 text-green-800">{t("plan_draft.share_link_title")}</h3>
                              <p className="text-xs text-green-700 mb-4">{t("plan_draft.share_link_desc")}</p>
                            </div>
                            {shareUrl && (
                              <div className="flex gap-2">
                                <Input value={shareUrl} readOnly className="bg-white" />
                                <Button onClick={() => navigator.clipboard.writeText(shareUrl)}>{t("plan_draft.copy")}</Button>
                              </div>
                            )}
                          </div>

                          <div className="p-4 bg-blue-50 border border-blue-200 rounded-lg flex flex-col justify-between">
                            <div>
                              <h3 className="font-bold text-sm mb-2 text-blue-800">{t("plan_draft.tshirt_chart_title")}</h3>
                              <p className="text-xs text-blue-700 mb-4">{t("plan_draft.tshirt_chart_desc")}</p>
                              {proposal?.tshirt_chart && (
                                <img src={proposal.tshirt_chart} alt={t("plan_draft.tshirt_chart_alt")} className="mb-4 max-h-32 rounded border object-contain bg-white" />
                              )}
                            </div>
                            <div className="flex items-center gap-2">
                              <Input
                                type="file"
                                accept="image/*"
                                className="bg-white cursor-pointer"
                                onChange={handleUploadChart}
                                disabled={uploadingChart}
                              />
                              {uploadingChart && <Loader2 className="w-4 h-4 animate-spin text-blue-600" />}
                            </div>
                          </div>
                        </div>
                      )}
                      {canEdit && (
                        <div className="p-4 bg-amber-50 border border-amber-200 rounded-lg mb-6">
                          <h3 className="font-bold text-sm mb-2 text-amber-800">{t("plan_draft.date_options_title")}</h3>
                          <p className="text-xs text-amber-700 mb-4">{t("plan_draft.date_options_desc")}</p>
                          <div className="space-y-2">
                            {dateOptionsList.map((opt, idx) => (
                              <div key={idx} className="flex items-center gap-2">
                                <Input
                                  type="date"
                                  lang="vi-VN"
                                  value={opt.start}
                                  min={dateOptionMinISO}
                                  max={dateOptionMaxISO}
                                  onChange={(e) => handleDateOptionChange(idx, "start", e.target.value)}
                                  onBlur={() => handleDateOptionBlur(idx, "start")}
                                  className="bg-white max-w-[180px]"
                                />
                                <span className="text-xs text-amber-700">{t("plan_draft.date_options_to")}</span>
                                <Input
                                  type="date"
                                  lang="vi-VN"
                                  value={opt.end}
                                  min={opt.start || dateOptionMinISO}
                                  max={dateOptionMaxISO}
                                  onChange={(e) => handleDateOptionChange(idx, "end", e.target.value)}
                                  onBlur={() => handleDateOptionBlur(idx, "end")}
                                  className="bg-white max-w-[180px]"
                                />
                                <Button variant="destructive" size="sm" onClick={() => handleRemoveDateOption(idx)}>{t("plan_draft.delete")}</Button>
                              </div>
                            ))}
                            {dateOptionsList.length === 0 && (
                              <p className="text-xs text-amber-700/70 italic">{t("plan_draft.date_options_empty")}</p>
                            )}
                          </div>
                          <Button variant="outline" size="sm" className="mt-3 bg-white" onClick={handleAddDateOption} disabled={savingDateOptions}>
                            {savingDateOptions ? <Loader2 className="w-4 h-4 animate-spin" /> : t("plan_draft.add_date_option")}
                          </Button>
                        </div>
                      )}
                      <div className="flex justify-between items-center bg-slate-50 p-4 rounded-lg border">
                        <div>
                          <h3 className="font-bold text-lg">{t("plan_draft.total_responses")}</h3>
                          <p className="text-3xl font-bold text-primary">{votesData.total_responses}</p>
                        </div>
                        {canEdit && (
                          <div className="flex flex-col items-end gap-2">
                            <div className="flex items-center gap-2">
                              <span className="text-sm text-gray-600">{t("plan_draft.vehicle_capacity")}</span>
                              <Input
                                type="number"
                                min="1"
                                value={busCapacity}
                                onChange={(e) => setBusCapacity(parseInt(e.target.value) || 45)}
                                className="w-20"
                              />
                            </div>
                            <Button onClick={handleAllocation} disabled={allocating || votesData.total_responses === 0}>
                              {t("plan_draft.allocate_rooms_buses")}
                            </Button>
                          </div>
                        )}
                      </div>
                    </div>

                    {allocationResult && (
                      <div className="mb-8 space-y-6">
                        <div className="bg-blue-50 border border-blue-200 p-4 rounded-lg">
                          <h3 className="font-bold text-lg text-primary flex items-center mb-2"> {t("plan_draft.allocation_result_title")}</h3>
                          <p className="text-sm text-gray-700">{allocationResult.summary}</p>
                        </div>

                        <div className="grid md:grid-cols-2 gap-6">
                          {/* Rooms */}
                          <div>
                            <h4 className="font-bold flex items-center mb-4"><BedDouble className="w-4 h-4 mr-2 text-primary" /> {t("plan_draft.hotel_list")}</h4>
                            <div className="space-y-3">
                              {allocationResult.rooms?.map((room: any, idx: number) => (
                                <div key={idx} className="p-3 border rounded-lg bg-white shadow-sm">
                                  <div className="flex justify-between border-b pb-2 mb-2">
                                    <span className="font-semibold">{room.room_name}</span>
                                    <span className="text-sm text-gray-500">{room.type}</span>
                                  </div>
                                  <ul className="text-sm space-y-1">
                                    {room.occupants?.map((occ: string, i: number) => <li key={i}>• {occ}</li>)}
                                  </ul>
                                </div>
                              ))}
                            </div>
                          </div>

                          {/* Buses */}
                          <div>
                            <h4 className="font-bold flex items-center mb-4"><Bus className="w-4 h-4 mr-2 text-primary" /> {t("plan_draft.bus_list")}</h4>
                            <div className="space-y-3">
                              {allocationResult.buses?.map((bus: any, idx: number) => (
                                <div key={idx} className="p-3 border rounded-lg bg-white shadow-sm">
                                  <div className="flex justify-between border-b pb-2 mb-2">
                                    <span className="font-semibold">{bus.bus_name}</span>
                                    <span className="text-sm text-gray-500">{bus.type}</span>
                                  </div>
                                  <ul className="text-sm space-y-1">
                                    {bus.occupants?.map((occ: string, i: number) => <li key={i}>• {occ}</li>)}
                                  </ul>
                                </div>
                              ))}
                            </div>
                          </div>
                        </div>
                      </div>
                    )}

                    <div className="flex items-center justify-between mb-4">
                      <div className="flex gap-2">
                        {aiSummary ? (
                          <div className="p-4 bg-primary/5 border border-primary/20 rounded-xl max-w-3xl mb-4 text-sm whitespace-pre-wrap">
                            <h4 className="font-bold flex items-center mb-2"> {t("plan_draft.survey_summary_title")}</h4>
                            {aiSummary}
                          </div>
                        ) : (
                          <Button onClick={handleSummarizeVotes} disabled={summarizing} variant="outline" className="border-primary/20 hover:bg-primary/5 text-primary">
                            {summarizing ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Sparkles className="w-4 h-4 mr-2" />}
                            {t("plan_draft.summarize_votes_ai")}
                          </Button>
                        )}
                      </div>
                    </div>

                    <div className="rounded-md border">
                      <Table>
                        <TableHeader className="bg-slate-50 dark:bg-slate-900">
                          <TableRow>
                            <TableHead>{t("plan_draft.col_full_name")}</TableHead>
                            <TableHead>{t("plan_draft.col_attending")}</TableHead>
                            <TableHead>{t("plan_draft.col_gender")}</TableHead>
                            <TableHead>{t("plan_draft.col_venue_chosen")}</TableHead>
                            <TableHead>{t("plan_draft.col_date_chosen")}</TableHead>
                            <TableHead>{t("plan_draft.col_special_requirements")}</TableHead>
                            <TableHead>{t("plan_draft.col_shirt_size")}</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {votesData.votes?.length > 0 ? [...new Map(votesData.votes.map((v: any) => [v.voter_name, v])).values()].map((v: any, idx: number) => {
                            let venueName = proposal.recommended_venues.find((rv: any) => rv.venue_id === v.venue_id)?.venue_name;
                            if (!venueName && v.feedback && v.feedback.includes("[Đã chọn địa điểm tuỳ chỉnh:")) {
                              const match = v.feedback.match(/\[Đã chọn địa điểm tuỳ chỉnh:\s(.*?)\]/);
                              if (match) venueName = match[1];
                            }
                            venueName = venueName || t("plan_draft.not_chosen");

                            return (
                              <TableRow key={idx}>
                                <TableCell className="font-medium">{v.voter_name}</TableCell>
                                <TableCell>
                                  {v.is_attending ? <span className="text-green-600 font-bold">{t("plan_draft.yes")}</span> : <span className="text-red-500 font-bold">{t("plan_draft.no")}</span>}
                                </TableCell>
                                <TableCell>{v.gender || "-"}</TableCell>
                                <TableCell>{venueName}</TableCell>
                                <TableCell>{v.voted_date || "-"}</TableCell>
                                <TableCell>{v.dietary_restrictions || "-"}</TableCell>
                                <TableCell>{v.shirt_size || "-"}</TableCell>
                              </TableRow>
                            )
                          }) : (
                            <TableRow>
                              <TableCell colSpan={7} className="text-center py-8 text-gray-500">{t("plan_draft.no_responses")}</TableCell>
                            </TableRow>
                          )}
                        </TableBody>
                      </Table>
                    </div>
                  </TabsContent>
                </div>
              </Tabs>
            </div>
          </div>

          {/* Copilot Sidebar (Desktop) */}
          <div className="lg:col-span-1 hidden lg:block h-full">
            <CopilotSidebar
              proposalId={proposalId as string}
              proposal={proposal}
              setProposal={setProposal}
              canEdit={canEdit}
            />
          </div>
        </div>
      </div>

      {/* ─── Save-conflict Modal ─────────────────────────── */}
      <Dialog open={showConflictDialog} onOpenChange={setShowConflictDialog}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>{t("plan_draft.conflict_dialog_title")}</DialogTitle>
            <DialogDescription>{t("plan_draft.conflict_dialog_desc")}</DialogDescription>
          </DialogHeader>
          <div className="flex justify-end gap-2 mt-4">
            <Button variant="outline" onClick={() => setShowConflictDialog(false)}>
              {t("plan_draft.conflict_dialog_keep_editing")}
            </Button>
            <Button onClick={reloadProposal}>
              {t("plan_draft.conflict_dialog_reload")}
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      {/* ─── Activity Detail Modal ─────────────────────────── */}
      <Dialog open={!!selectedActivity} onOpenChange={open => !open && setSelectedActivity(null)}>
        <DialogContent className="max-w-md p-0 overflow-hidden border-0 shadow-2xl rounded-2xl">
          {/* Cover: real venue photo if we have one, otherwise a category icon (no fake stock photo) */}
          {(() => {
            const explorerMatch = explorerVenues.find((item: any) => (item.venue || item).name === selectedActivity?.venue_name)
            const realImage = explorerMatch ? (explorerMatch.venue || explorerMatch).image_urls?.[0] : null
            const { icon: VisualIcon, gradient } = getActivityVisual(selectedActivity)
            return (
              <div className="w-full h-48 relative bg-gray-100">
                {realImage ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={realImage} alt={selectedActivity?.activity || ""} className="w-full h-full object-cover" />
                ) : (
                  <div className={`w-full h-full bg-gradient-to-br ${gradient} flex items-center justify-center`}>
                    <VisualIcon className="h-16 w-16 text-white/70" />
                  </div>
                )}
                <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/40 to-transparent" />
                <div className="absolute bottom-5 left-5 right-5 text-white">
                  <h2 className="text-xl font-bold leading-tight drop-shadow-md">{selectedActivity?.activity}</h2>
                  <div className="text-sm text-gray-200 mt-1.5 flex items-center gap-2 font-medium">
                    <Clock className="h-4 w-4" />
                    {selectedActivity?.time} ({t("plan_draft.minutes", { n: selectedActivity?.duration_minutes })})
                  </div>
                </div>
              </div>
            )
          })()}

          <div className="p-6 space-y-6">
            {/* Description */}
            {selectedActivity?.description && (
              <p className="text-[15px] text-gray-700 leading-relaxed">
                {selectedActivity.description}
              </p>
            )}

            {/* Venue (if not accommodation) */}
            {selectedActivity?.venue_name && !selectedActivity.venue_name.toLowerCase().includes("tại khách sạn") && !selectedActivity.venue_name.toLowerCase().includes("lưu trú") && (
              <div className="flex items-start gap-4 p-4 bg-gray-50/80 rounded-2xl border border-gray-100/80">
                <div className="h-12 w-12 rounded-full bg-blue-100/50 flex items-center justify-center flex-shrink-0 text-blue-600">
                  <MapPin className="h-5 w-5" />
                </div>
                <div className="pt-0.5">
                  <div className="text-[11px] font-bold text-gray-400 uppercase tracking-wider mb-1">{t("plan_draft.activity_venue")}</div>
                  {(() => {
                    // selectedActivity is the same schedule item, so it carries
                    // its own venue_id/map_link directly now — fall back to the
                    // old recommended_venues name-match (hotel-only) for older
                    // proposals generated before this existed.
                    const match = proposal?.recommended_venues?.find((v: any) => v.venue_name === selectedActivity.venue_name)
                    const venueId = selectedActivity.venue_id || (match && !match.not_in_database ? match.venue_id : null)
                    const externalLink = selectedActivity.map_link || match?.google_search_link
                    if (venueId) {
                      return (
                        <Link href={`/venue/${venueId}`} target="_blank" className="text-primary font-semibold hover:underline flex items-center gap-1.5 text-[15px]">
                          {selectedActivity.venue_name}
                          <ExternalLink className="h-3.5 w-3.5 opacity-70" />
                        </Link>
                      )
                    }
                    if (externalLink) {
                      return (
                        <a href={externalLink} target="_blank" rel="noopener noreferrer" className="text-primary font-semibold hover:underline flex items-center gap-1.5 text-[15px]">
                          {selectedActivity.venue_name}
                          <ExternalLink className="h-3.5 w-3.5 opacity-70" />
                        </a>
                      )
                    }
                    return <div className="font-semibold text-gray-900 text-[15px]">{selectedActivity.venue_name}</div>
                  })()}
                </div>
              </div>
            )}

            {/* Cost */}
            {selectedActivity?.estimated_cost > 0 && (
              <div className="flex items-center gap-4 px-2">
                <div className="h-10 w-10 rounded-full bg-green-50 flex items-center justify-center flex-shrink-0 text-green-600">
                  <Banknote className="h-5 w-5" />
                </div>
                <div>
                  <div className="text-[11px] font-bold text-gray-400 uppercase tracking-wider">{t("plan_draft.estimated_cost")}</div>
                  <div className="font-bold text-green-700 text-lg">{selectedActivity.estimated_cost?.toLocaleString()} VNĐ</div>
                </div>
              </div>
            )}

            {/* Tips */}
            {selectedActivity?.tips?.length > 0 && (
              <div className="bg-amber-50/50 rounded-2xl p-5 border border-amber-100/50">
                <div className="flex items-center gap-2 text-[13px] font-bold text-amber-800 uppercase tracking-wider mb-3">
                  <Lightbulb className="h-4 w-4" /> {t("plan_draft.tips_notes")}
                </div>
                <ul className="space-y-2.5">
                  {selectedActivity.tips.map((tip: string, i: number) => (
                    <li key={i} className="flex items-start gap-2.5 text-sm text-gray-700 leading-relaxed">
                      <span className="text-amber-500 font-bold mt-0.5 text-lg leading-none">•</span> {tip}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </DialogContent>
      </Dialog>
    </>
  )
}
