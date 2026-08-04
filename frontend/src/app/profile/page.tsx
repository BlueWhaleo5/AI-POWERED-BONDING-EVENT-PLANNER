"use client"

import { useState, useEffect, Suspense } from "react"
import { useSearchParams, useRouter } from "next/navigation"
import { useAuth } from "@/lib/auth-context"
import { getMyProfile, updateMyProfile } from "@/lib/api"
import { API_BASE_URL } from "@/lib/api"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { useToast } from "@/hooks/use-toast"
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar"
import Link from "next/link"
import {
  User, Phone, MapPin, Mail, CreditCard, Settings, Crown,
  Loader2, Save, Check, Sun, Moon, Monitor, Type, ArrowRight, ExternalLink
} from "lucide-react"

function ProfileContent() {
  const { user } = useAuth()
  const router = useRouter()
  const searchParams = useSearchParams()
  const defaultTab = searchParams.get("tab") || "profile"
  const { toast } = useToast()

  const [profile, setProfile] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [form, setForm] = useState<any>({})
  const [planStatus, setPlanStatus] = useState<{ plan: string; subscription_status: string | null } | null>(null)

  useEffect(() => {
    if (!user) return
    fetch(`${API_BASE_URL}/payments/status`, { credentials: "include" })
      .then(r => r.json())
      .then(setPlanStatus)
      .catch(() => {})
  }, [user])

  useEffect(() => {
    if (!user) { router.push("/login"); return }
    getMyProfile().then(p => {
      setProfile(p)
      setForm({
        full_name: p.full_name || "",
        phone: p.phone || "",
        city: p.city || "",
        avatar_url: p.avatar_url || "",
        id_card_number: p.id_card_number || "",
        id_card_front_url: p.id_card_front_url || "",
        id_card_back_url: p.id_card_back_url || "",
      })
    }).finally(() => setLoading(false))
  }, [user, router])

  const update = (field: string, value: any) => setForm((prev: any) => ({ ...prev, [field]: value }))

  const handleSaveProfile = async () => {
    setSaving(true)
    try {
      const updated = await updateMyProfile(form)
      setProfile(updated)
      // Invalidate auth/me để React Query tự refresh thông tin user mới
      const { queryClient } = await import("@/lib/query-client")
      queryClient.invalidateQueries({ queryKey: ["auth", "me"] })
      toast({ title: "Đã lưu hồ sơ", description: "Thông tin cá nhân đã được cập nhật" })
    } catch (e: any) {
      toast({ title: "Lỗi", description: e.message, variant: "destructive" })
    } finally {
      setSaving(false)
    }
  }


  const handleSaveSettings = async (newSettings: any) => {
    try {
      await updateMyProfile({ settings: newSettings })
      toast({ title: "Đã lưu cài đặt" })
    } catch (e: any) {
      toast({ title: "Lỗi", description: e.message, variant: "destructive" })
    }
  }

  if (loading) return <div className="flex justify-center py-24"><Loader2 className="h-8 w-8 animate-spin text-primary" /></div>

  const initials = profile?.full_name
    ? profile.full_name.split(" ").map((n: string) => n[0]).join("").slice(0, 2).toUpperCase()
    : profile?.email?.slice(0, 2).toUpperCase() || "?"

  const currentSettings = profile?.settings || {}

  const THEME_OPTIONS = [
    { value: "light", label: "Sáng", icon: Sun },
    { value: "dark", label: "Tối", icon: Moon },
    { value: "system", label: "Hệ thống", icon: Monitor },
  ]
  const FONT_OPTIONS = [
    { value: "small", label: "Nhỏ" },
    { value: "medium", label: "Vừa" },
    { value: "large", label: "Lớn" },
  ]
  const LANG_OPTIONS = [
    { value: "vi", label: "Tiếng Việt" },
    { value: "en", label: "English" },
  ]

  return (
    <div className="container mx-auto py-8 px-4 max-w-3xl">
      {/* Profile Header */}
      <div className="flex items-center gap-4 mb-8 p-6 bg-white border rounded-xl shadow-sm">
        <Avatar className="h-20 w-20">
          <AvatarImage src={profile?.avatar_url || ""} />
          <AvatarFallback className="bg-primary text-white text-2xl font-bold">{initials}</AvatarFallback>
        </Avatar>
        <div>
          <h1 className="text-xl font-bold">{profile?.full_name || "Chưa có tên"}</h1>
          <p className="text-gray-500 text-sm">{profile?.email}</p>
          <span className={`inline-block mt-1 text-xs rounded-full px-2.5 py-0.5 font-medium ${planStatus?.plan === "pro" && planStatus?.subscription_status === "active" ? "bg-emerald-100 text-emerald-700" : "bg-blue-100 text-blue-700"}`}>
            {planStatus?.plan === "pro" && planStatus?.subscription_status === "active" ? "Gói Pro · Không giới hạn" : "Gói Free · 3 kế hoạch mới/tháng, tối đa 5 lưu trữ"}
          </span>
        </div>
      </div>

      <Tabs defaultValue={defaultTab}>
        <TabsList className="mb-6 bg-white border">
          <TabsTrigger value="profile" className="gap-1.5"><User className="h-4 w-4" />Hồ sơ</TabsTrigger>
          <TabsTrigger value="subscription" className="gap-1.5"><Crown className="h-4 w-4" />Gói đăng ký</TabsTrigger>
          <TabsTrigger value="settings" className="gap-1.5"><Settings className="h-4 w-4" />Cài đặt</TabsTrigger>
        </TabsList>

        {/* PROFILE TAB */}
        <TabsContent value="profile">
          <div className="bg-white border rounded-xl p-6 space-y-5 shadow-sm">
            <h2 className="font-semibold text-lg border-b pb-3">Thông tin cá nhân</h2>
            <div className="grid sm:grid-cols-2 gap-4">
              <div>
                <label className="text-sm font-medium mb-1.5 block flex items-center gap-1.5">
                  <User className="h-3.5 w-3.5" /> Họ và tên
                </label>
                <Input value={form.full_name} onChange={e => update("full_name", e.target.value)} placeholder="Nguyễn Văn A" />
              </div>
              <div>
                <label className="text-sm font-medium mb-1.5 block flex items-center gap-1.5">
                  <Mail className="h-3.5 w-3.5" /> Email
                </label>
                <Input value={profile?.email} disabled className="bg-slate-50 text-gray-500" />
              </div>
              <div>
                <label className="text-sm font-medium mb-1.5 block flex items-center gap-1.5">
                  <Phone className="h-3.5 w-3.5" /> Số điện thoại
                </label>
                <Input value={form.phone} onChange={e => update("phone", e.target.value)} placeholder="0901234567" />
              </div>
              <div>
                <label className="text-sm font-medium mb-1.5 block flex items-center gap-1.5">
                  <MapPin className="h-3.5 w-3.5" /> Thành phố
                </label>
                <Input value={form.city} onChange={e => update("city", e.target.value)} placeholder="Hồ Chí Minh" />
              </div>
              <div className="sm:col-span-2">
                <label className="text-sm font-medium mb-1.5 block flex items-center gap-1.5">
                  <User className="h-3.5 w-3.5" /> Ảnh đại diện (URL)
                </label>
                <Input value={form.avatar_url} onChange={e => update("avatar_url", e.target.value)} placeholder="https://example.com/avatar.jpg" />
              </div>
            </div>

            <div className="border-t pt-5">
              <h3 className="font-semibold mb-3 flex items-center gap-1.5 text-sm">
                <CreditCard className="h-4 w-4" /> Giấy tờ tuỳ thân <span className="text-gray-400 font-normal">(tùy chọn)</span>
              </h3>
              <div className="grid sm:grid-cols-2 gap-4">
                <div className="sm:col-span-2">
                  <label className="text-sm font-medium mb-1.5 block">Số CMND/CCCD</label>
                  <Input value={form.id_card_number} onChange={e => update("id_card_number", e.target.value)} placeholder="012345678901" maxLength={12} />
                </div>
                <div>
                  <label className="text-sm font-medium mb-1.5 block flex items-center gap-1.5">
                    Ảnh mặt trước (URL)
                  </label>
                  <Input value={form.id_card_front_url} onChange={e => update("id_card_front_url", e.target.value)} placeholder="https://example.com/front.jpg" />
                </div>
                <div>
                  <label className="text-sm font-medium mb-1.5 block flex items-center gap-1.5">
                    Ảnh mặt sau (URL)
                  </label>
                  <Input value={form.id_card_back_url} onChange={e => update("id_card_back_url", e.target.value)} placeholder="https://example.com/back.jpg" />
                </div>
              </div>
            </div>

            <Button onClick={handleSaveProfile} disabled={saving} className="gap-2">
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              Lưu hồ sơ
            </Button>
          </div>
        </TabsContent>

        {/* SUBSCRIPTION TAB */}
        <TabsContent value="subscription">
          <SubscriptionTab orgPlan={profile?.org_plan ?? "free"} />
        </TabsContent>

        {/* SETTINGS TAB */}
        <TabsContent value="settings">
          <div className="bg-white border rounded-xl p-6 shadow-sm space-y-6">
            <h2 className="font-semibold text-lg border-b pb-3">Tuỳ chỉnh giao diện</h2>

            {/* Theme */}
            <div>
              <label className="text-sm font-semibold mb-3 flex items-center gap-1.5 block">
                <Sun className="h-4 w-4" /> Giao diện
              </label>
              <div className="flex gap-2">
                {THEME_OPTIONS.map(t => {
                  const Icon = t.icon
                  const active = (currentSettings.theme || "system") === t.value
                  return (
                    <button key={t.value}
                      onClick={() => handleSaveSettings({ ...currentSettings, theme: t.value })}
                      className={`flex items-center gap-2 px-4 py-2 rounded-lg border text-sm font-medium transition-all ${active ? "bg-primary text-white border-primary" : "bg-white hover:bg-slate-50 border-gray-200"}`}
                    >
                      <Icon className="h-4 w-4" /> {t.label}
                    </button>
                  )
                })}
              </div>
            </div>

            {/* Font Size */}
            <div>
              <label className="text-sm font-semibold mb-3 flex items-center gap-1.5 block">
                <Type className="h-4 w-4" /> Cỡ chữ
              </label>
              <div className="flex gap-2">
                {FONT_OPTIONS.map(f => {
                  const active = (currentSettings.font_size || "medium") === f.value
                  return (
                    <button key={f.value}
                      onClick={() => handleSaveSettings({ ...currentSettings, font_size: f.value })}
                      className={`px-4 py-2 rounded-lg border text-sm font-medium transition-all ${active ? "bg-primary text-white border-primary" : "bg-white hover:bg-slate-50 border-gray-200"}`}
                    >
                      {f.label}
                    </button>
                  )
                })}
              </div>
            </div>

            {/* Language */}
            <div>
              <label className="text-sm font-semibold mb-3 block">Ngôn ngữ</label>
              <div className="flex gap-2">
                {LANG_OPTIONS.map(l => {
                  const active = (currentSettings.language || "vi") === l.value
                  return (
                    <button key={l.value}
                      onClick={() => handleSaveSettings({ ...currentSettings, language: l.value })}
                      className={`px-4 py-2 rounded-lg border text-sm font-medium transition-all ${active ? "bg-primary text-white border-primary" : "bg-white hover:bg-slate-50 border-gray-200"}`}
                    >
                      {l.label}
                    </button>
                  )
                })}
              </div>
            </div>
          </div>
        </TabsContent>
      </Tabs>
    </div>
  )
}

export default function ProfilePage() {
  return (
    <Suspense fallback={<div className="flex justify-center py-24"><Loader2 className="h-8 w-8 animate-spin text-primary" /></div>}>
      <ProfileContent />
    </Suspense>
  )
}

// ── SubscriptionTab ──────────────────────────────────────────────────────

function SubscriptionTab({ orgPlan }: { orgPlan: string }) {
  const [status, setStatus] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [actionLoading, setActionLoading] = useState(false)
  const { toast } = useToast()

  useEffect(() => {
    fetch(`${API_BASE_URL}/payments/status`, { credentials: "include" })
      .then(r => r.json())
      .then(d => setStatus(d))
      .catch(() => setStatus({ plan: orgPlan, subscription_status: null }))
      .finally(() => setLoading(false))
  }, [orgPlan])

  const handleCheckout = async () => {
    setActionLoading(true)
    try {
      const res = await fetch(`${API_BASE_URL}/payments/checkout`, {
        method: "POST", credentials: "include",
        headers: { "Content-Type": "application/json" },
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || "Lỗi")
      window.location.href = data.checkout_url
    } catch (e: any) {
      toast({ title: "Lỗi", description: e.message, variant: "destructive" })
      setActionLoading(false)
    }
  }

  const handlePortal = async () => {
    setActionLoading(true)
    try {
      const res = await fetch(`${API_BASE_URL}/payments/portal`, {
        method: "POST", credentials: "include",
        headers: { "Content-Type": "application/json" },
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || "Lỗi")
      window.location.href = data.portal_url
    } catch (e: any) {
      toast({ title: "Lỗi", description: e.message, variant: "destructive" })
      setActionLoading(false)
    }
  }

  if (loading) return <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-primary" /></div>

  const isPro = status?.plan === "pro" && status?.subscription_status === "active"

  return (
    <div className="space-y-4">
      {/* Current Plan Card */}
      <div className="bg-white border rounded-xl p-6 shadow-sm">
        <h2 className="font-semibold text-lg border-b pb-3 mb-4">Gói hiện tại</h2>

        {isPro ? (
          <div className="flex items-center justify-between p-4 bg-emerald-50 border border-emerald-200 rounded-lg">
            <div>
              <div className="font-bold text-emerald-800 flex items-center gap-2">
                <Crown className="h-5 w-5" /> Gói Pro
              </div>
              <div className="text-sm text-emerald-600">
                Không giới hạn kế hoạch · Workspace cộng tác
                {status?.current_period_end && (
                  <span> · Hết hạn {new Date(status.current_period_end).toLocaleDateString("vi-VN")}</span>
                )}
              </div>
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={handlePortal}
              disabled={actionLoading}
              className="gap-1.5"
            >
              {actionLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : <ExternalLink className="h-4 w-4" />}
              Quản lý
            </Button>
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between p-4 bg-blue-50 border border-blue-200 rounded-lg mb-4">
              <div>
                <div className="font-bold text-blue-800">Gói Free</div>
                <div className="text-sm text-blue-600">Tạo tối đa 5 kế hoạch · Lưu địa điểm yêu thích</div>
              </div>
              <span className="bg-blue-100 text-blue-700 text-xs font-bold px-3 py-1 rounded-full">Đang dùng</span>
            </div>

            <div className="p-4 bg-gradient-to-br from-emerald-500 to-teal-600 rounded-xl text-white">
              <Crown className="h-6 w-6 mb-2 opacity-80" />
              <div className="font-bold text-xl mb-1">Nâng cấp lên Pro</div>
              {/* Must match pricing/page.tsx's PLANS[pro].price and backend MOMO_PRO_MONTHLY_AMOUNT/Stripe price */}
              <div className="text-3xl font-extrabold mb-3">50.000₫<span className="text-base font-normal opacity-80">/tháng</span></div>
              <ul className="space-y-1.5 mb-5">
                {["Không giới hạn kế hoạch", "Workspace cộng tác realtime", "Xuất PDF/Excel không giới hạn"].map(f => (
                  <li key={f} className="flex items-center gap-2 text-sm opacity-90">
                    <Check className="h-4 w-4 flex-shrink-0" /> {f}
                  </li>
                ))}
              </ul>
              <Button
                id="btn-upgrade-pro"
                onClick={handleCheckout}
                disabled={actionLoading}
                className="w-full bg-white text-emerald-800 hover:bg-emerald-50 font-semibold gap-2"
              >
                {actionLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowRight className="h-4 w-4" />}
                {actionLoading ? "Đang chuyển hướng..." : "Nâng cấp ngay"}
              </Button>
            </div>
          </>
        )}
      </div>

      {/* Link to full pricing */}
      <Link href="/pricing" className="flex items-center justify-center gap-2 text-sm text-slate-500 hover:text-slate-700 py-2">
        So sánh tất cả các gói <ArrowRight className="h-3.5 w-3.5" />
      </Link>
    </div>
  )
}
