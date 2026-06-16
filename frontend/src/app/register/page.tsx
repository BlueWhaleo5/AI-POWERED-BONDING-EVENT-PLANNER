"use client"

import { useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { Compass, Loader2, Eye, EyeOff, CheckCircle2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useAuth } from "@/lib/auth-context"
import { register } from "@/lib/api"

export default function RegisterPage() {
  const { signIn } = useAuth()
  const router = useRouter()
  const [form, setForm] = useState({
    email: "", password: "", confirmPassword: "", fullName: "", orgName: ""
  })
  const [showPw, setShowPw] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")

  const update = (field: string, value: string) => setForm(prev => ({ ...prev, [field]: value }))

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError("")
    if (form.password !== form.confirmPassword) {
      setError("Mật khẩu xác nhận không khớp")
      return
    }
    if (form.password.length < 8) {
      setError("Mật khẩu phải có ít nhất 8 ký tự")
      return
    }
    setLoading(true)
    try {
      const data = await register(form.email, form.password, form.fullName, form.orgName || form.fullName + "'s Team")
      data.email = form.email
      signIn(data)
      router.push("/dashboard")
    } catch (err: any) {
      setError(err.message || "Đăng ký thất bại")
    } finally {
      setLoading(false)
    }
  }

  const features = [
    "Tạo kế hoạch chuyến đi với AI trong 1 phút",
    "Lưu địa điểm yêu thích, lên kế hoạch nhanh hơn",
    "Chia sẻ link bình chọn cho cả nhóm",
    "Xuất kế hoạch ra PDF, Excel chuyên nghiệp",
  ]

  return (
    <div className="min-h-screen flex">
      {/* Left: Branding */}
      <div className="hidden lg:flex lg:w-1/2 bg-gradient-to-br from-violet-600 via-indigo-600 to-blue-600 flex-col justify-center p-12 text-white">
        <Compass className="h-14 w-14 mb-6 opacity-90" />
        <h1 className="text-4xl font-bold mb-4">Bắt đầu miễn phí</h1>
        <p className="opacity-80 mb-8 text-lg">Tạo tài khoản và trải nghiệm ngay 5 kế hoạch đầu tiên hoàn toàn miễn phí.</p>
        <ul className="space-y-3">
          {features.map(f => (
            <li key={f} className="flex items-start gap-3">
              <CheckCircle2 className="h-5 w-5 mt-0.5 flex-shrink-0 opacity-80" />
              <span className="opacity-90 text-sm">{f}</span>
            </li>
          ))}
        </ul>
      </div>

      {/* Right: Form */}
      <div className="flex-1 flex items-center justify-center p-6 overflow-y-auto">
        <div className="w-full max-w-sm py-8">
          <div className="flex items-center gap-2 mb-8 lg:hidden">
            <Compass className="h-6 w-6 text-primary" />
            <span className="text-xl font-bold">BondAI</span>
          </div>
          <h2 className="text-2xl font-bold mb-1">Tạo tài khoản</h2>
          <p className="text-gray-500 text-sm mb-6">
            Đã có tài khoản?{" "}
            <Link href="/login" className="text-primary font-medium hover:underline">
              Đăng nhập
            </Link>
          </p>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="text-sm font-medium mb-1.5 block">Họ và tên</label>
              <Input
                id="reg-fullname"
                placeholder="Nguyễn Văn A"
                value={form.fullName}
                onChange={e => update("fullName", e.target.value)}
                required
              />
            </div>
            <div>
              <label className="text-sm font-medium mb-1.5 block">Email</label>
              <Input
                id="reg-email"
                type="email"
                placeholder="ten@email.com"
                value={form.email}
                onChange={e => update("email", e.target.value)}
                required
                autoComplete="email"
              />
            </div>
            <div>
              <label className="text-sm font-medium mb-1.5 block">Tên nhóm / Tổ chức <span className="text-gray-400 font-normal">(tùy chọn)</span></label>
              <Input
                id="reg-org"
                placeholder="Công ty ABC hoặc Gia đình Nguyễn"
                value={form.orgName}
                onChange={e => update("orgName", e.target.value)}
              />
            </div>
            <div>
              <label className="text-sm font-medium mb-1.5 block">Mật khẩu</label>
              <div className="relative">
                <Input
                  id="reg-password"
                  type={showPw ? "text" : "password"}
                  placeholder="Tối thiểu 8 ký tự"
                  value={form.password}
                  onChange={e => update("password", e.target.value)}
                  required
                  className="pr-10"
                />
                <button type="button" onClick={() => setShowPw(v => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600">
                  {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>
            <div>
              <label className="text-sm font-medium mb-1.5 block">Xác nhận mật khẩu</label>
              <Input
                id="reg-confirm-password"
                type="password"
                placeholder="Nhập lại mật khẩu"
                value={form.confirmPassword}
                onChange={e => update("confirmPassword", e.target.value)}
                required
              />
            </div>

            {error && (
              <div className="text-sm text-red-600 bg-red-50 border border-red-200 rounded-md px-3 py-2">
                {error}
              </div>
            )}

            <Button type="submit" className="w-full" disabled={loading}>
              {loading ? <Loader2 className="h-4 w-4 mr-2 animate-spin" /> : null}
              Tạo tài khoản
            </Button>
            <p className="text-xs text-gray-400 text-center">
              Bằng cách đăng ký, bạn đồng ý với{" "}
              <Link href="#" className="underline">Điều khoản dịch vụ</Link> của chúng tôi.
            </p>
          </form>
        </div>
      </div>
    </div>
  )
}
