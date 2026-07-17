"use client"

import { useState, useEffect, useCallback, useRef, Suspense } from "react"
import { useParams, useSearchParams } from "next/navigation"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Loader2, Sparkles, MapPin, Clock, Banknote, ListChecks, ThumbsUp, MessageSquare, Send, ExternalLink } from "lucide-react"
import { API_BASE_URL, getPublicSuggestions, suggestVenue, toggleSuggestionVote, getPublicComments, addPublicComment } from "@/lib/api"
import Link from "next/link"
import { VoteNotificationBell } from "@/components/vote/VoteNotificationBell"
import { useVoteSocket } from "@/hooks/use-vote-socket"

export default function PublicPlanViewPage() {
  return (
    <Suspense fallback={<div className="flex justify-center py-20"><Loader2 className="animate-spin h-8 w-8 text-primary" /></div>}>
      <PublicPlanViewContent />
    </Suspense>
  )
}

function PublicPlanViewContent() {
  const { token } = useParams()
  const searchParams = useSearchParams()

  const [sessionData, setSessionData] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")

  const [guestName, setGuestName] = useState(searchParams.get("name") || "")
  const { realtimeNotifications } = useVoteSocket(token as string, guestName)

  const [suggestions, setSuggestions] = useState<any[]>([])
  const [suggestionsLoading, setSuggestionsLoading] = useState(false)
  const [newSuggestionName, setNewSuggestionName] = useState("")
  const [newSuggestionNote, setNewSuggestionNote] = useState("")
  const [submittingSuggestion, setSubmittingSuggestion] = useState(false)

  const [commentItemRef, setCommentItemRef] = useState("general")
  const [comments, setComments] = useState<any[]>([])
  const [commentsLoading, setCommentsLoading] = useState(false)
  const [newComment, setNewComment] = useState("")
  const [postingComment, setPostingComment] = useState(false)

  useEffect(() => {
    if (!token) return
    let mounted = true
    const fetchProposal = async () => {
      try {
        const res = await fetch(`${API_BASE_URL}/proposals/public/${token}`)
        if (!res.ok) throw new Error("Link không hợp lệ hoặc đã hết hạn")
        const data = await res.json()
        if (!mounted) return
        setSessionData(data)
      } catch (err: any) {
        if (!mounted) return
        setError(err.message)
      } finally {
        if (mounted) setLoading(false)
      }
    }
    fetchProposal()
    return () => { mounted = false }
  }, [token])

  // Bumped on every fetch start so a slower, now-stale response can't
  // overwrite state set by a newer one (e.g. a burst of realtime
  // notifications firing several overlapping refetches).
  const suggestionsSeqRef = useRef(0)
  const commentsSeqRef = useRef(0)

  const fetchSuggestions = useCallback(async () => {
    if (!token) return
    const seq = ++suggestionsSeqRef.current
    setSuggestionsLoading(true)
    try {
      const data = await getPublicSuggestions(token as string)
      if (seq !== suggestionsSeqRef.current) return
      setSuggestions(Array.isArray(data) ? data : [])
    } catch (err) {
      if (seq !== suggestionsSeqRef.current) return
      setSuggestions([])
    } finally {
      if (seq === suggestionsSeqRef.current) setSuggestionsLoading(false)
    }
  }, [token])

  const fetchComments = useCallback(async () => {
    if (!token) return
    const seq = ++commentsSeqRef.current
    setCommentsLoading(true)
    try {
      const data = await getPublicComments(token as string, commentItemRef)
      if (seq !== commentsSeqRef.current) return
      setComments(Array.isArray(data) ? data : [])
    } catch (err) {
      if (seq !== commentsSeqRef.current) return
      setComments([])
    } finally {
      if (seq === commentsSeqRef.current) setCommentsLoading(false)
    }
  }, [token, commentItemRef])

  useEffect(() => { fetchSuggestions() }, [fetchSuggestions])
  useEffect(() => {
    if (commentItemRef) fetchComments()
  }, [commentItemRef, fetchComments])

  useEffect(() => {
    if (realtimeNotifications.length > 0) {
      const latest = realtimeNotifications[0];
      if (latest.notification_type === "new_suggestion" || latest.notification_type === "new_vote") {
        fetchSuggestions();
      }
      if (latest.notification_type === "new_comment") {
        fetchComments();
      }
    }
  }, [realtimeNotifications, fetchSuggestions, fetchComments])

  const requireName = () => {
    if (!guestName.trim()) {
      alert("Vui lòng nhập tên của bạn trước")
      return false
    }
    return true
  }

  const handleSuggestVenue = async () => {
    if (!requireName() || !newSuggestionName.trim()) return
    setSubmittingSuggestion(true)
    try {
      await suggestVenue(token as string, {
        suggested_by_name: guestName.trim(),
        venue_name: newSuggestionName.trim(),
        note: newSuggestionNote.trim() || undefined,
      })
      setNewSuggestionName("")
      setNewSuggestionNote("")
      await fetchSuggestions()
    } catch (err: any) {
      alert(err.message)
    } finally {
      setSubmittingSuggestion(false)
    }
  }

  const handleToggleVote = async (suggestionId: string) => {
    if (!requireName()) return
    try {
      await toggleSuggestionVote(token as string, suggestionId, guestName.trim())
      await fetchSuggestions()
    } catch (err: any) {
      alert(err.message)
    }
  }

  const handleAddComment = async () => {
    if (!requireName() || !newComment.trim()) return
    setPostingComment(true)
    try {
      await addPublicComment(token as string, {
        item_ref: commentItemRef,
        content: newComment.trim(),
        guest_name: guestName.trim(),
      })
      setNewComment("")
      await fetchComments()
    } catch (err: any) {
      alert(err.message)
    } finally {
      setPostingComment(false)
    }
  }

  if (loading) return <div className="flex justify-center py-20"><Loader2 className="animate-spin h-8 w-8 text-primary" /></div>
  if (error) return <div className="text-center py-20 text-red-500 font-bold">{error}</div>

  const proposal = sessionData?.proposal

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-950 py-8 px-4">
      <div className="max-w-4xl mx-auto space-y-6">
        <div className="flex items-start justify-between mb-4">
          <div className="flex-1 text-center space-y-2">
            <h1 className="text-3xl font-bold text-primary">{proposal?.title || "Kế hoạch chuyến đi"}</h1>
            {proposal?.executive_summary && <p className="text-gray-500 max-w-2xl mx-auto">{proposal.executive_summary}</p>}
            <p className="text-xs text-gray-400">Bạn đang xem ở chế độ chỉ xem - không thể chỉnh sửa kế hoạch</p>
          </div>
          <div className="flex-shrink-0 mt-1 ml-4">
            <VoteNotificationBell token={token as string} realtimeNotifications={realtimeNotifications} />
          </div>
        </div>

        <Card className="bg-white dark:bg-slate-950">
          <CardContent className="pt-4 flex flex-wrap items-center gap-3">
            <span className="text-sm font-medium">Tên của bạn:</span>
            <Input className="h-9 w-56" placeholder="Nhập tên để bình luận/bình chọn" value={guestName} onChange={e => setGuestName(e.target.value)} />
          </CardContent>
        </Card>

        <div className="bg-white dark:bg-slate-950 border rounded-xl shadow-sm">
          <Tabs defaultValue="venues" className="w-full">
            <div className="border-b px-4 py-2 bg-slate-50 dark:bg-slate-900 rounded-t-xl overflow-x-auto">
              <TabsList className="bg-transparent">
                <TabsTrigger value="venues"><MapPin className="w-4 h-4 mr-2" /> Địa điểm</TabsTrigger>
                <TabsTrigger value="timeline"><Clock className="w-4 h-4 mr-2" /> Lịch trình</TabsTrigger>
                <TabsTrigger value="budget"><Banknote className="w-4 h-4 mr-2" /> Ngân sách</TabsTrigger>
                <TabsTrigger value="checklist"><ListChecks className="w-4 h-4 mr-2" /> Checklist</TabsTrigger>
                <TabsTrigger value="suggestions">
                  <ThumbsUp className="w-4 h-4 mr-2" /> Đề xuất từ nhóm
                  {suggestions.length > 0 && <span className="ml-1.5 text-xs bg-primary text-white rounded-full px-1.5">{suggestions.length}</span>}
                </TabsTrigger>
                <TabsTrigger value="comments"><MessageSquare className="w-4 h-4 mr-2" /> Bình luận</TabsTrigger>
              </TabsList>
            </div>

            <div className="p-6">
              {/* VENUES (read-only) */}
              <TabsContent value="venues" className="mt-0 outline-none">
                <div className="grid gap-4 sm:grid-cols-2">
                  {proposal?.recommended_venues?.map((v: any, idx: number) => (
                    <div key={v.venue_id || idx} className="border rounded-xl p-4 hover:border-primary/40 transition-colors">
                      <div className="flex items-start justify-between gap-2 mb-1">
                        <h3 className="font-bold text-lg">{v.venue_name}</h3>
                        {v.venue_id && /^[0-9a-f]{8}-[0-9a-f]{4}/.test(v.venue_id) && (
                          <Link href={`/venue/${v.venue_id}`} target="_blank" className="text-primary hover:text-primary/80 flex-shrink-0" title="Xem chi tiết">
                            <ExternalLink className="h-4 w-4" />
                          </Link>
                        )}
                      </div>
                      {v.why_recommended && <p className="text-sm text-gray-500 mb-2">{v.why_recommended}</p>}
                      {v.address && (
                        <div className="flex items-start text-xs text-gray-500 mb-2 gap-1">
                          <MapPin className="h-3.5 w-3.5 shrink-0 mt-0.5" />
                          <span>{v.address}</span>
                        </div>
                      )}

                      {v.ota_supported && (
                        <div className="flex flex-wrap items-center gap-2 mb-2">
                          {v.ota_available === undefined ? (
                            <>
                              <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-slate-100 text-slate-500 border border-slate-200">
                                Tự liên hệ đặt
                              </span>
                              {v.google_search_link && (
                                <a href={v.google_search_link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-medium text-slate-700 bg-slate-200 hover:bg-slate-300 transition-colors shadow-sm border border-slate-300">
                                  Tìm trên Google <ExternalLink className="w-2.5 h-2.5" />
                                </a>
                              )}
                            </>
                          ) : v.ota_available ? (
                            <>
                              <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-emerald-100 text-emerald-800 border border-emerald-200">
                                Còn phòng
                              </span>
                              {v.ota_price && (
                                <span
                                  className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-blue-50 text-blue-700 border border-blue-200 cursor-help"
                                  title="Đây là giá bán lẻ tham khảo trên OTA. Khi đặt đoàn đông (MICE), bạn nên liên hệ trực tiếp khách sạn để thương lượng giá chiết khấu tốt hơn."
                                >
                                  Giá: {v.ota_price.toLocaleString()}đ/đêm (*)
                                </span>
                              )}
                            </>
                          ) : (
                            <>
                              <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-rose-100 text-rose-800 border border-rose-200">
                                Hết phòng trên Booking
                              </span>
                              {v.google_search_link && (
                                <a href={v.google_search_link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium text-slate-700 bg-slate-200 hover:bg-slate-300 transition-colors shadow-sm border border-slate-300">
                                  Liên hệ trực tiếp (Google) <ExternalLink className="w-2.5 h-2.5" />
                                </a>
                              )}
                            </>
                          )}
                        </div>
                      )}

                      <div className="flex items-center text-xs text-primary font-medium">
                        <Banknote className="h-3 w-3 mr-1" /> Chi phí: {v.estimated_cost?.toLocaleString()} VNĐ
                      </div>
                    </div>
                  ))}
                  {!proposal?.recommended_venues?.length && <p className="text-gray-500 col-span-2 text-center py-8">Chưa có địa điểm nào.</p>}
                </div>
                <div className="text-[11px] text-slate-500 italic mt-3">
                  (*) Lưu ý: Giá hiển thị ở trên là giá bán lẻ tham khảo trên OTA. Khi tổ chức sự kiện cho đoàn đông, liên hệ trực tiếp khách sạn (qua nút Google) thường sẽ nhận được báo giá đoàn (MICE) hoặc các gói combo chiết khấu ưu đãi tốt hơn rất nhiều.
                </div>
              </TabsContent>

              {/* TIMELINE (read-only) */}
              <TabsContent value="timeline" className="mt-0 outline-none space-y-6">
                {proposal?.schedule?.map((day: any, dIdx: number) => (
                  <div key={dIdx}>
                    <h4 className="font-bold mb-3">Ngày {day.day}</h4>
                    <div className="space-y-2">
                      {day.timeline?.map((item: any, iIdx: number) => (
                        <div key={iIdx} className="flex gap-3 border rounded-lg p-3">
                          <span className="font-semibold text-primary w-14 shrink-0">{item.time}</span>
                          <div>
                            <p className="font-medium">{item.activity}</p>
                            <p className="text-sm text-gray-500">{item.venue_name}</p>
                            {item.estimated_cost > 0 && <p className="text-xs text-gray-400">~{item.estimated_cost?.toLocaleString()} VNĐ</p>}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
                {!proposal?.schedule?.length && <p className="text-gray-500 text-center py-8">Chưa có lịch trình.</p>}
              </TabsContent>

              {/* BUDGET (read-only) */}
              <TabsContent value="budget" className="mt-0 outline-none">
                {proposal?.budget_breakdown ? (
                  <div className="grid sm:grid-cols-2 gap-3">
                    {Object.entries(proposal.budget_breakdown).map(([key, value]: any) => (
                      <div key={key} className="flex justify-between border rounded-lg p-3">
                        <span className="capitalize text-gray-600">{key.replace(/_/g, " ")}</span>
                        <span className="font-semibold">{Number(value).toLocaleString()} VNĐ</span>
                      </div>
                    ))}
                  </div>
                ) : <p className="text-gray-500 text-center py-8">Chưa có ngân sách.</p>}
              </TabsContent>

              {/* CHECKLIST (read-only) */}
              <TabsContent value="checklist" className="mt-0 outline-none space-y-4">
                {proposal?.checklist?.map((section: any, sIdx: number) => (
                  <div key={sIdx} className="border rounded-lg p-4">
                    <h4 className="font-bold mb-2">{section.timeframe}</h4>
                    <ul className="space-y-1 text-sm list-disc list-inside text-gray-700">
                      {section.tasks?.map((task: string, tIdx: number) => {
                        const done = !!proposal?.checklist_progress?.[`${sIdx}-${tIdx}`]
                        return <li key={tIdx} className={done ? "line-through text-gray-400" : ""}>{task}</li>
                      })}
                    </ul>
                  </div>
                ))}
                {!proposal?.checklist?.length && <p className="text-gray-500 text-center py-8">Chưa có checklist.</p>}
              </TabsContent>

              {/* SUGGESTIONS + VOTE */}
              <TabsContent value="suggestions" className="mt-0 outline-none space-y-4">
                <div className="border rounded-xl p-4 bg-slate-50 space-y-3">
                  <p className="text-sm font-medium">Đề xuất thêm một địa điểm khác</p>
                  <div className="grid sm:grid-cols-2 gap-3">
                    <Input placeholder="Tên địa điểm" value={newSuggestionName} onChange={e => setNewSuggestionName(e.target.value)} />
                    <Input placeholder="Ghi chú (không bắt buộc)" value={newSuggestionNote} onChange={e => setNewSuggestionNote(e.target.value)} />
                  </div>
                  <Button type="button" variant="outline" size="sm" onClick={handleSuggestVenue} disabled={submittingSuggestion || !newSuggestionName.trim()}>
                    {submittingSuggestion ? <Loader2 className="animate-spin h-4 w-4 mr-2" /> : null} Gửi đề xuất
                  </Button>
                </div>

                {suggestionsLoading ? (
                  <div className="flex justify-center py-8"><Loader2 className="w-5 h-5 animate-spin text-primary" /></div>
                ) : suggestions.length === 0 ? (
                  <p className="text-center py-8 text-gray-500">Chưa có đề xuất nào.</p>
                ) : (
                  <div className="grid sm:grid-cols-2 gap-3">
                    {suggestions.map((s: any) => {
                      const hasVoted = s.voter_names?.includes(guestName.trim())
                      return (
                        <div key={s.id} className="border rounded-xl p-3 flex justify-between items-start gap-2">
                          <div>
                            <p className="font-semibold">{s.venue_name}</p>
                            <p className="text-xs text-gray-500">bởi {s.suggested_by_name}</p>
                            {s.note && <p className="text-sm text-gray-600 mt-1">{s.note}</p>}
                          </div>
                          <Button type="button" size="sm" variant={hasVoted ? "default" : "outline"} onClick={() => handleToggleVote(s.id)}>
                            <ThumbsUp className="w-3 h-3 mr-1" /> {s.vote_count}
                          </Button>
                        </div>
                      )
                    })}
                  </div>
                )}
              </TabsContent>

              {/* COMMENTS */}
              <TabsContent value="comments" className="mt-0 outline-none">
                <div className="flex items-center gap-2 mb-4">
                  <span className="text-sm font-medium">Mục:</span>
                  <select
                    className="flex h-9 rounded-md border border-input bg-background px-3 py-1 text-sm"
                    value={commentItemRef}
                    onChange={e => setCommentItemRef(e.target.value)}
                  >
                    <option value="general">Chung</option>
                    <option value="venues">Địa điểm</option>
                    <option value="timeline">Lịch trình</option>
                    <option value="budget">Ngân sách</option>
                    <option value="checklist">Checklist</option>
                  </select>
                </div>

                <div className="space-y-3 mb-4 max-h-96 overflow-y-auto">
                  {commentsLoading ? (
                    <div className="flex justify-center py-8"><Loader2 className="w-5 h-5 animate-spin text-primary" /></div>
                  ) : comments.length === 0 ? (
                    <p className="text-center py-8 text-gray-500">Chưa có bình luận trong mục này</p>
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
                    placeholder="Viết bình luận..."
                    value={newComment}
                    onChange={e => setNewComment(e.target.value)}
                    onKeyDown={e => { if (e.key === "Enter") handleAddComment() }}
                  />
                  <Button onClick={handleAddComment} disabled={postingComment || !newComment.trim()}>
                    {postingComment ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
                  </Button>
                </div>
              </TabsContent>
            </div>
          </Tabs>
        </div>
      </div>
    </div>
  )
}
