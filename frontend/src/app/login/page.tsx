"use client"

import { useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { Compass, Loader2, Eye, EyeOff, ArrowLeft } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useAuth } from "@/lib/auth-context"
import { AnimatedBackground } from "@/components/ui/animated-background"
import { GlassCard } from "@/components/ui/glass-card"
import { useTranslation } from "react-i18next"

export default function LoginPage() {
  const { t } = useTranslation()
  const { signIn } = useAuth()
  const router = useRouter()
  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [showPw, setShowPw] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError("")
    setLoading(true)
    try {
      await signIn(email, password)
      router.push("/dashboard")
    } catch (err: any) {
      setError(err.message || t("login.error_default"))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center relative overflow-hidden p-4">
      <AnimatedBackground />

      {/* Back button */}
      <Link href="/" className="absolute top-8 left-8 flex items-center gap-2 text-sm font-medium text-muted-foreground hover:text-foreground transition-colors z-20">
        <ArrowLeft className="h-4 w-4" /> {t("login.back_home")}
      </Link>

      <div className="w-full max-w-md z-10 animate-fade-in-up">
        <div className="flex flex-col items-center mb-8 text-center">
          <Link href="/" className="inline-flex items-center justify-center h-16 w-16 rounded-2xl bg-primary/20 text-primary mb-6 shadow-xl shadow-primary/10 hover:scale-110 transition-transform">
            <Compass className="h-8 w-8" />
          </Link>
          <h1 className="text-3xl font-heading font-bold mb-2">{t("login.welcome")}</h1>
          <p className="text-muted-foreground">{t("login.subtitle")}</p>
        </div>

        <GlassCard className="p-8 border-white/10 shadow-2xl">
          <form onSubmit={handleSubmit} className="space-y-5">
            <div className="space-y-1.5">
              <label className="text-sm font-semibold ml-1">{t("login.email")}</label>
              <Input
                id="login-email"
                type="email"
                placeholder="ten@email.com"
                value={email}
                onChange={e => setEmail(e.target.value)}
                required
                autoComplete="email"
                className="h-12 bg-background/50 border-white/10 focus-visible:ring-primary/50"
              />
            </div>
            <div className="space-y-1.5">
              <div className="flex items-center justify-between ml-1">
                <label className="text-sm font-semibold">{t("login.password")}</label>
                <Link href="#" className="text-xs text-primary hover:underline font-medium">{t("login.forgot_password")}</Link>
              </div>
              <div className="relative">
                <Input
                  id="login-password"
                  type={showPw ? "text" : "password"}
                  placeholder="••••••••"
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  required
                  autoComplete="current-password"
                  className="h-12 bg-background/50 border-white/10 focus-visible:ring-primary/50 pr-10"
                />
                <button
                  type="button"
                  onClick={() => setShowPw(v => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground transition-colors"
                >
                  {showPw ? <EyeOff className="h-5 w-5" /> : <Eye className="h-5 w-5" />}
                </button>
              </div>
            </div>

            {error && (
              <div className="text-sm text-red-500 bg-red-500/10 border border-red-500/20 rounded-lg px-4 py-3">
                {error}
              </div>
            )}

            <Button type="submit" className="w-full h-12 text-base font-bold bg-primary text-primary-foreground hover:bg-primary/90 shadow-lg shadow-primary/20 hover:shadow-xl hover:shadow-primary/30 transition-all mt-4" disabled={loading}>
              {loading ? <Loader2 className="h-5 w-5 mr-2 animate-spin" /> : null}
              {t("login.submit")}
            </Button>
          </form>

          <div className="mt-8 text-center text-sm text-muted-foreground">
            {t("login.no_account")}{" "}
            <Link href="/register" className="font-bold text-foreground hover:text-primary transition-colors hover:underline">
              {t("login.register_now")}
            </Link>
          </div>
        </GlassCard>
      </div>
    </div>
  )
}
