"use client"

import { Suspense, useState } from "react"
import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { Compass, Loader2, Eye, EyeOff, ArrowLeft, CheckCircle2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useAuth } from "@/lib/auth-context"
import { AnimatedBackground } from "@/components/ui/animated-background"
import { GlassCard } from "@/components/ui/glass-card"
import { useTranslation } from "react-i18next"

export default function RegisterPage() {
  return (
    <Suspense fallback={<div className="min-h-screen flex items-center justify-center"><Loader2 className="h-8 w-8 animate-spin" /></div>}>
      <RegisterContent />
    </Suspense>
  )
}

function RegisterContent() {
  const { t } = useTranslation()
  const { signUp } = useAuth()
  const router = useRouter()
  const searchParams = useSearchParams()
  // Present when arriving from a co-editor invitation email (see
  // proposals.py:set_co_editor) — the invited email is locked and the token
  // is required server-side to claim that placeholder account.
  const inviteToken = searchParams.get("invite_token") || ""
  const inviteEmail = searchParams.get("email") || ""
  const nextPath = searchParams.get("next") || "/dashboard"
  const [form, setForm] = useState({
    email: inviteEmail, password: "", confirmPassword: "", fullName: "", orgName: ""
  })
  const [showPw, setShowPw] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")

  const update = (field: string, value: string) => setForm(prev => ({ ...prev, [field]: value }))

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError("")
    if (form.password !== form.confirmPassword) {
      setError(t("register.error_password_mismatch"))
      return
    }
    if (form.password.length < 8) {
      setError(t("register.error_password_short"))
      return
    }
    setLoading(true)
    try {
      await signUp(form.email, form.password, form.fullName, form.orgName || form.fullName + "'s Team", inviteToken || undefined)
      router.push(nextPath)
    } catch (err: any) {
      setError(err.message || t("register.error_default"))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center relative overflow-hidden p-4 pt-16 lg:pt-4">
      <AnimatedBackground />

      {/* Back button */}
      <Link href="/" className="absolute top-8 left-8 flex items-center gap-2 text-sm font-medium text-muted-foreground hover:text-foreground transition-colors z-20">
        <ArrowLeft className="h-4 w-4" /> {t("register.back_home")}
      </Link>

      <div className="w-full max-w-5xl z-10 animate-fade-in-up flex gap-8">

        {/* Left Side: Value Prop (Desktop only) */}
        <div className="hidden lg:flex flex-col justify-center flex-1 pr-8">
          <Link href="/" className="inline-flex items-center justify-center h-16 w-16 rounded-2xl bg-primary/20 text-primary mb-6 shadow-xl shadow-primary/10 hover:scale-110 transition-transform">
            <Compass className="h-8 w-8" />
          </Link>
          <h1 className="text-4xl lg:text-5xl font-heading font-black mb-6">{t("register.hero_title_1")} <span className="text-transparent bg-clip-text bg-gradient-to-r from-primary to-secondary">{t("register.hero_title_2")}</span></h1>
          <p className="text-muted-foreground text-lg mb-8 max-w-md">
            {t("register.hero_subtitle")}
          </p>

          <ul className="space-y-4">
            {[
              t("register.feature_1"),
              t("register.feature_2"),
              t("register.feature_3"),
              t("register.feature_4"),
            ].map(f => (
              <li key={f} className="flex items-center gap-3">
                <div className="rounded-full bg-primary/20 p-1">
                  <CheckCircle2 className="h-4 w-4 text-primary" />
                </div>
                <span className="font-medium">{f}</span>
              </li>
            ))}
          </ul>
        </div>

        {/* Right Side: Form */}
        <div className="w-full lg:w-[480px]">
          <GlassCard className="p-8 border-white/10 shadow-2xl">
            <div className="lg:hidden flex flex-col items-center text-center mb-8">
              <Link href="/" className="inline-flex items-center justify-center h-14 w-14 rounded-2xl bg-primary/20 text-primary mb-4">
                <Compass className="h-6 w-6" />
              </Link>
              <h1 className="text-2xl font-heading font-bold mb-2">{t("register.title")}</h1>
            </div>

            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="space-y-1.5 md:col-span-2">
                  <label className="text-sm font-semibold ml-1">{t("register.full_name")}</label>
                  <Input
                    id="reg-fullname"
                    placeholder="Nguyễn Văn A"
                    value={form.fullName}
                    onChange={e => update("fullName", e.target.value)}
                    required
                    className="h-11 bg-background/50 border-white/10 focus-visible:ring-primary/50"
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-sm font-semibold ml-1">{t("register.email")}</label>
                  <Input
                    id="reg-email"
                    type="email"
                    placeholder="ten@email.com"
                    value={form.email}
                    onChange={e => update("email", e.target.value)}
                    required
                    autoComplete="email"
                    readOnly={!!inviteToken}
                    className={`h-11 bg-background/50 border-white/10 focus-visible:ring-primary/50 ${inviteToken ? "opacity-70 cursor-not-allowed" : ""}`}
                  />
                </div>
                <div className="space-y-1.5">
                  <label className="text-sm font-semibold ml-1">{t("register.org_name")}</label>
                  <Input
                    id="reg-org"
                    placeholder={t("register.org_name_optional")}
                    value={form.orgName}
                    onChange={e => update("orgName", e.target.value)}
                    className="h-11 bg-background/50 border-white/10 focus-visible:ring-primary/50"
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="text-sm font-semibold ml-1">{t("register.password")}</label>
                <div className="relative">
                  <Input
                    id="reg-password"
                    type={showPw ? "text" : "password"}
                    placeholder="Tối thiểu 8 ký tự"
                    value={form.password}
                    onChange={e => update("password", e.target.value)}
                    required
                    className="h-11 bg-background/50 border-white/10 focus-visible:ring-primary/50 pr-10"
                  />
                  <button type="button" onClick={() => setShowPw(v => !v)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground">
                    {showPw ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                  </button>
                </div>
              </div>
              <div className="space-y-1.5">
                <label className="text-sm font-semibold ml-1">{t("register.confirm_password")}</label>
                <Input
                  id="reg-confirm-password"
                  type="password"
                  placeholder="Nhập lại mật khẩu"
                  value={form.confirmPassword}
                  onChange={e => update("confirmPassword", e.target.value)}
                  required
                  className="h-11 bg-background/50 border-white/10 focus-visible:ring-primary/50"
                />
              </div>

              {error && (
                <div className="text-sm text-red-500 bg-red-500/10 border border-red-500/20 rounded-lg px-4 py-3">
                  {error}
                </div>
              )}

              <Button type="submit" className="w-full h-12 text-base font-bold bg-primary text-primary-foreground hover:bg-primary/90 shadow-lg shadow-primary/20 hover:shadow-xl hover:shadow-primary/30 transition-all mt-6" disabled={loading}>
                {loading ? <Loader2 className="h-5 w-5 mr-2 animate-spin" /> : null}
                {t("register.submit")}
              </Button>

              <p className="text-[11px] text-muted-foreground text-center mt-4">
                {t("register.terms_prefix")}{" "}
                <Link href="#" className="underline hover:text-foreground">{t("register.terms_link")}</Link> {t("register.terms_suffix")}
              </p>
            </form>

            <div className="mt-6 text-center text-sm text-muted-foreground border-t border-border/50 pt-6">
              {t("register.have_account")}{" "}
              <Link href="/login" className="font-bold text-foreground hover:text-primary transition-colors hover:underline">
                {t("register.login_now")}
              </Link>
            </div>
          </GlassCard>
        </div>
      </div>
    </div>
  )
}
