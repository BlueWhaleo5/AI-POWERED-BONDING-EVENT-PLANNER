"use client"

import { useState, useEffect } from "react"
import { useParams, useRouter } from "next/navigation"
import { Card, CardContent, CardHeader, CardTitle, CardDescription, CardFooter } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Loader2, Calendar, MapPin, Check, Sparkles } from "lucide-react"
import { API_BASE_URL } from "@/lib/api"
import { VoteNotificationBell } from "@/components/vote/VoteNotificationBell"
import { useVoteSocket } from "@/hooks/use-vote-socket"

export default function PublicVotePage() {
  const { token } = useParams()
  const router = useRouter()
  const [sessionData, setSessionData] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")

  const [formData, setFormData] = useState({
    voter_name: "",
    venue_id: "",
    rating: 5,
    voted_date: "",
    is_attending: true,
    dietary_restrictions: "",
    shirt_size: "M",
    gender: "",
    plus_ones: 0
  })

  const [submitting, setSubmitting] = useState(false)
  const { realtimeNotifications } = useVoteSocket(token as string, formData.voter_name)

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

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!formData.voter_name) {
      alert("Vui lòng nhập tên của bạn")
      return
    }

    setSubmitting(true)
    try {
      const isUUID = (str: string) => /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(str);
      let final_venue_id = null;
      let final_feedback = "";

      if (formData.venue_id) {
        if (isUUID(formData.venue_id)) {
          final_venue_id = formData.venue_id;
        } else {
          // If the AI hallucinated a string like "uuid-1" or user manually added "new-venue-xxx",
          // Postgres will crash if we send it to a UUID column. We save the name in feedback instead.
          const selectedVenue = sessionData?.proposal?.recommended_venues?.find((v: any) => v.venue_id === formData.venue_id);
          if (selectedVenue) {
            final_feedback = `[Đã chọn địa điểm tuỳ chỉnh: ${selectedVenue.venue_name}]`;
          }
        }
      }

      const payload = {
        ...formData,
        venue_id: final_venue_id,
        voted_date: formData.voted_date || null,
        gender: formData.gender || null,
        dietary_restrictions: formData.dietary_restrictions || null,
        shirt_size: formData.shirt_size || null,
        feedback: final_feedback || null
      }

      const res = await fetch(`${API_BASE_URL}/proposals/vote/${sessionData.session_id}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      })
      if (!res.ok) {
        let errorMsg = "Không thể gửi bình chọn";
        try {
          const errData = await res.json();
          if (errData.detail) {
            if (Array.isArray(errData.detail)) {
              errorMsg = errData.detail.map((e: any) => `${e.loc.join('.')}: ${e.msg}`).join(', ');
            } else {
              errorMsg = errData.detail;
            }
          }
        } catch (e) { }
        throw new Error(errorMsg)
      }
      // Sau khi xác nhận xong, đưa khách đến trang xem kế hoạch (read-only)
      // để họ xem chi tiết, bình luận và bình chọn cho các đề xuất của nhóm.
      router.push(`/vote/${token}/plan?name=${encodeURIComponent(formData.voter_name)}`)
    } catch (err: any) {
      alert(`Có lỗi xảy ra: ${err.message}`)
      setSubmitting(false)
    }
  }

  if (loading) return <div className="flex justify-center py-20"><Loader2 className="animate-spin h-8 w-8 text-primary" /></div>
  if (error) return <div className="text-center py-20 text-red-500 font-bold">{error}</div>

  const proposal = sessionData?.proposal

  // Xây dựng 2 lựa chọn ngày khảo sát dựa trên event_date thực tế của proposal
  // (thay vì ngày cứng không liên quan đến chuyến đi)
  const fmtDate = (d: Date) => d.toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" })
  const buildDateRangeLabel = (start: Date, durationDays: number) => {
    const end = new Date(start)
    end.setDate(end.getDate() + Math.max(durationDays - 1, 0))
    return durationDays > 1 ? `${fmtDate(start)} - ${fmtDate(end)}` : fmtDate(start)
  }
  const rawEventDate = proposal?.input_matrix?.event_date
  const durationDays = proposal?.input_matrix?.duration_days || 1
  const dateOptions: string[] = (() => {
    // Ưu tiên các khoảng ngày do người tạo kế hoạch tự chọn (tab Bình chọn ở
    // trang nháp kế hoạch) — mỗi lựa chọn là { start, end } tường minh, không
    // còn suy ra ngày về từ duration_days cố định nữa (proposal cũ lưu dạng
    // string chỉ có ngày đi vẫn được hỗ trợ, suy ra ngày về như trước).
    // Chỉ khi họ chưa cấu hình gì mới suy ra 2 lựa chọn mặc định từ event_date.
    // Defensive against bad data (e.g. a native date input committing a
    // partially-typed year like "0202" instead of "2026") — never surface a
    // garbled date to a voter, just drop that option.
    const thisYear = new Date().getFullYear()
    const isPlausibleYear = (d: Date) => d.getFullYear() >= thisYear - 1 && d.getFullYear() <= thisYear + 10

    const rawOptions: unknown[] = Array.isArray(proposal?.date_options) ? proposal.date_options : []
    const custom = rawOptions
      .map((entry) => {
        if (entry && typeof entry === "object" && "start" in (entry as any)) {
          const { start, end } = entry as { start: string; end: string }
          if (!start) return null
          const startDate = new Date(start)
          if (isNaN(startDate.getTime()) || !isPlausibleYear(startDate)) return null
          const endDate = end ? new Date(end) : startDate
          if (isNaN(endDate.getTime()) || !isPlausibleYear(endDate) || endDate.getTime() === startDate.getTime()) return fmtDate(startDate)
          return `${fmtDate(startDate)} - ${fmtDate(endDate)}`
        }
        if (typeof entry === "string" && entry) {
          const d = new Date(entry)
          if (isNaN(d.getTime())) return entry
          return isPlausibleYear(d) ? buildDateRangeLabel(d, durationDays) : null
        }
        return null
      })
      .filter((v): v is string => !!v)
    if (custom.length > 0) return custom
    if (!rawEventDate) return []
    const base = new Date(rawEventDate)
    if (isNaN(base.getTime())) return []
    const altWeekLater = new Date(base)
    altWeekLater.setDate(altWeekLater.getDate() + 7)
    return [buildDateRangeLabel(base, durationDays), buildDateRangeLabel(altWeekLater, durationDays)]
  })()

  return (
    <div className="min-h-screen bg-slate-50 dark:bg-slate-950 py-8 px-4">
      <div className="max-w-3xl mx-auto space-y-6">
        <div className="flex items-start justify-between mb-8">
          <div className="flex-1 text-center space-y-2">
            <div className="flex justify-center mb-2">
            </div>
            <h1 className="text-3xl font-bold text-primary">{proposal?.title || "Bình chọn Địa điểm & Lịch trình"}</h1>
            <p className="text-gray-500">Vui lòng đọc kỹ các đề xuất và điền thông tin bên dưới để Bonding tổ chức chuyến đi chu đáo nhất</p>
          </div>
          <div className="flex-shrink-0 mt-2 ml-4">
            <VoteNotificationBell token={token as string} realtimeNotifications={realtimeNotifications} />
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-6">
          {/* VENUE SELECTION */}
          <Card>
            <CardHeader>
              <CardTitle className="text-xl">1. Chọn Địa điểm bạn yêu thích</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                {proposal?.recommended_venues?.map((v: any, idx: number) => {
                  const isSelected = formData.venue_id === v.venue_id
                  return (
                    <div
                      key={v.venue_id || `venue-${idx}`}
                      onClick={() => setFormData({ ...formData, venue_id: v.venue_id })}
                      className={`border-2 rounded-xl p-4 cursor-pointer transition-all ${isSelected ? "border-primary bg-blue-50 dark:bg-blue-900/20" : "border-slate-200 hover:border-blue-200"
                        }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="font-bold text-lg mb-1">{v.venue_name}</h3>
                        {isSelected && <Check className="h-5 w-5 text-primary flex-shrink-0 mt-0.5" />}
                      </div>
                      <p className="text-sm text-gray-500 mb-2">{v.why_recommended}</p>

                      {v.ota_supported && (
                        <div className="flex flex-wrap items-center gap-2 mb-2">
                          {v.ota_available === undefined ? (
                            <>
                              <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-slate-100 text-slate-500 border border-slate-200">
                                Tự liên hệ đặt
                              </span>
                              {v.google_search_link && (
                                <a href={v.google_search_link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium text-slate-700 bg-slate-200 hover:bg-slate-300 transition-colors shadow-sm border border-slate-300">
                                  Tìm trên Google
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
                                  Liên hệ trực tiếp (Google)
                                </a>
                              )}
                            </>
                          )}
                        </div>
                      )}

                      <div className="flex items-center text-xs text-primary font-medium">
                        <MapPin className="h-3 w-3 mr-1" />
                        Dự toán: {v.estimated_cost?.toLocaleString()} VNĐ
                      </div>
                    </div>
                  )
                })}
              </div>
              <div className="px-6 pb-4 text-[11px] text-slate-500 italic">
                (*) Lưu ý: Giá hiển thị ở trên là giá bán lẻ tham khảo trên OTA. Khi tổ chức sự kiện cho đoàn đông, liên hệ trực tiếp khách sạn để thương lượng giá chiết khấu tốt hơn.
              </div>
            </CardContent>
          </Card>

          {/* DATE SELECTION */}
          <Card>
            <CardHeader>
              <CardTitle className="text-xl">2. Chọn Ngày đi (Khảo sát)</CardTitle>
            </CardHeader>
            <CardContent>
              {dateOptions.length > 0 ? (
                <div className="grid grid-cols-2 gap-4">
                  {dateOptions.map(date => (
                    <div
                      key={date}
                      onClick={() => setFormData({ ...formData, voted_date: date })}
                      className={`border-2 rounded-xl p-4 text-center cursor-pointer transition-all ${formData.voted_date === date ? "border-primary bg-blue-50 dark:bg-blue-900/20" : "border-slate-200 hover:border-blue-200"
                        }`}
                    >
                      <Calendar className="h-6 w-6 mx-auto mb-2 text-gray-400" />
                      <span className="font-medium">{date}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-sm text-gray-500">Ban tổ chức chưa cung cấp ngày dự kiến cụ thể.</p>
              )}
            </CardContent>
          </Card>

          {/* RSVP FORM */}
          <Card>
            <CardHeader>
              <CardTitle className="text-xl">3. Thông tin cá nhân</CardTitle>
              <CardDescription>Giúp Ban Tổ Chức chuẩn bị chu đáo hơn cho bạn</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="space-y-2">
                <Label>Họ và Tên</Label>
                <Input required value={formData.voter_name} onChange={e => setFormData({ ...formData, voter_name: e.target.value })} placeholder="Nguyễn Văn A" />
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div className="space-y-2">
                  <Label>Xác nhận tham gia</Label>
                  <select
                    className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background"
                    value={formData.is_attending ? "yes" : "no"}
                    onChange={e => setFormData({ ...formData, is_attending: e.target.value === "yes" })}
                  >
                    <option value="yes">Có, tôi sẽ đi</option>
                    <option value="no">Không, tôi bận</option>
                  </select>
                </div>
                <div className="space-y-2">
                  <Label>Giới tính</Label>
                  <select
                    className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background"
                    value={formData.gender}
                    onChange={e => setFormData({ ...formData, gender: e.target.value })}
                  >
                    <option value="">-- Chọn --</option>
                    <option value="Nam">Nam</option>
                    <option value="Nữ">Nữ</option>
                  </select>
                </div>
                <div className="space-y-2">
                  <Label>Size áo thun</Label>
                  <select
                    className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background"
                    value={formData.shirt_size}
                    onChange={e => setFormData({ ...formData, shirt_size: e.target.value })}
                  >
                    <option value="-">-</option>
                    <option value="S">S</option>
                    <option value="M">M</option>
                    <option value="L">L</option>
                    <option value="XL">XL</option>
                    <option value="XXL">XXL</option>
                  </select>
                  {proposal?.tshirt_chart && (
                    <div className="mt-4 p-4 border rounded-lg bg-slate-50">
                      <p className="text-sm font-medium mb-3 text-slate-700">Tham khảo Bảng Size Áo:</p>
                      <img
                        src={proposal.tshirt_chart}
                        alt="Bảng size áo"
                        className="w-full h-auto rounded border bg-white mb-3"
                      />
                      <a href={proposal.tshirt_chart} target="_blank" rel="noreferrer" className="text-sm text-blue-600 hover:underline inline-flex items-center">
                        <Sparkles className="w-3 h-3 mr-1" /> Mở ảnh kích thước lớn
                      </a>
                    </div>
                  )}
                </div>
              </div>
              <div className="space-y-2">
                <Label>Yêu cầu ăn uống (Không bắt buộc)</Label>
                <Input value={formData.dietary_restrictions} onChange={e => setFormData({ ...formData, dietary_restrictions: e.target.value })} placeholder="Ví dụ: Ăn chay, dị ứng tôm..." />
              </div>
            </CardContent>
            <CardFooter>
              <Button type="submit" className="w-full h-12 text-lg" disabled={submitting}>
                {submitting ? <Loader2 className="animate-spin h-5 w-5 mr-2" /> : <Check className="h-5 w-5 mr-2" />}
                Gửi Xác Nhận & Bình Chọn
              </Button>
            </CardFooter>
          </Card>
        </form>
      </div>
    </div>
  )
}
