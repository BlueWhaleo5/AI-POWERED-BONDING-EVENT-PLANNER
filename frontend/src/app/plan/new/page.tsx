"use client"

import { useState, useEffect } from "react"
import { useRouter } from "next/navigation"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { getMyFavorites } from "@/lib/api"
import { Sparkles, Loader2, Crown, Heart, MapPin, Users, Clock, Banknote, ArrowRight } from "lucide-react"
import Link from "next/link"
import { useAuth } from "@/lib/auth-context"
import { AnimatedBackground } from "@/components/ui/animated-background"
import { GlassCard } from "@/components/ui/glass-card"
import { useTranslation } from "react-i18next"

export default function NewPlanPage() {
  const router = useRouter()
  const { t } = useTranslation()
  const { user, isLoading } = useAuth()
  const [loading, setLoading] = useState(false)
  const [freeLimitHit, setFreeLimitHit] = useState(false)
  const [freeLimitMessage, setFreeLimitMessage] = useState<string | null>(null)
  const [budgetType, setBudgetType] = useState<"total" | "per_person">("total")
  const [formData, setFormData] = useState({
    budget: "",
    pax: "",
    duration: "1",
    location: "",
    requirements: "",
    eventDate: ""
  })
  const [favorites, setFavorites] = useState<any[]>([])

  useEffect(() => {
    if (user) {
      getMyFavorites().then(setFavorites).catch(() => { })
    }
  }, [user])

  useEffect(() => {
    // Read from URL parameters to pre-fill the form
    const searchParams = new URLSearchParams(window.location.search);
    const newFormData: any = {};
    if (searchParams.has("budget")) newFormData.budget = searchParams.get("budget");
    if (searchParams.has("pax")) newFormData.pax = searchParams.get("pax");
    if (searchParams.has("duration")) newFormData.duration = searchParams.get("duration");
    if (searchParams.has("location")) newFormData.location = searchParams.get("location");
    if (searchParams.has("date")) newFormData.eventDate = searchParams.get("date");
    if (searchParams.has("requirements")) newFormData.requirements = searchParams.get("requirements");
    
    if (Object.keys(newFormData).length > 0) {
      setFormData(prev => ({ ...prev, ...newFormData }));
    }
  }, []);

  const appendFavoriteToRequirements = (venueName: string) => {
    const preferText = t("plan_new.prefer_venue", { name: venueName })
    setFormData(prev => ({
      ...prev,
      requirements: prev.requirements
        ? `${prev.requirements}. ${preferText}`
        : preferText
    }))
  }

  function parseBudget(budgetStr: string, budgetType: string, pax: number): number {
    let numStr = budgetStr.replace(/[^0-9.]/g, '');
    let val = parseFloat(numStr) || 0;
    const lowerStr = budgetStr.toLowerCase();
    if (lowerStr.includes('k')) { val *= 1000; }
    else if (lowerStr.includes('m') || lowerStr.includes('tr')) { val *= 1000000; }
    if (val > 0 && val < 100000) { val *= 1000; }
    if (budgetType === "per_person") { val = val * Math.max(1, pax); }
    return val;
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    // useAuth's `user` comes from a react-query fetchMe() that's still
    // pending until isLoading flips false — submitting in that window (e.g.
    // a fresh page load where the user clicks fast) previously read a
    // stale `user === null` and bounced an already-logged-in person to
    // /login, losing everything they'd just filled in.
    if (isLoading) return
    if (!user) { router.push("/login"); return }
    setLoading(true)
    setFreeLimitHit(false)
    try {
      const { generateProposal } = await import("@/lib/api")
      const teamSize = parseInt(formData.pax) || 1;
      const budgetTotal = parseBudget(formData.budget, budgetType, teamSize);
      if (teamSize > 10000) { alert(t("plan_new.error_pax_max")); setLoading(false); return; }
      const durationDays = parseInt(formData.duration) || 1;
      if (durationDays > 7) { alert(t("plan_new.error_duration_max")); setLoading(false); return; }
      const budgetPerPerson = budgetTotal / teamSize;
      if (budgetPerPerson < 500000) { alert(t("plan_new.error_budget_min")); setLoading(false); return; }
      const inputMatrix = {
        budget_total: budgetTotal,
        team_size: teamSize,
        duration_days: durationDays,
        city: formData.location || "Ho Chi Minh City",
        event_date: formData.eventDate || undefined,
        objectives: ["Gắn kết đội ngũ"],
        soft_requirements: formData.requirements
      }
      const data = await generateProposal(inputMatrix)
      if (data && data.id) { router.push(`/plan/draft?id=${data.id}`) }
      else { alert(t("plan_new.error_generate_failed")); setLoading(false) }
    } catch (err: any) {
      if (err.message?.includes("FREE_PLAN_LIMIT")) {
        setFreeLimitHit(true)
        setFreeLimitMessage(err.message.replace(/^FREE_PLAN_LIMIT:\s*/, ""))
      }
      else { alert(err.message || t("plan_new.error_generate")) }
      setLoading(false)
    }
  }

  const handleChange = (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    setFormData({ ...formData, [e.target.name]: e.target.value })
  }

  return (
    <div className="min-h-screen flex items-center justify-center relative overflow-hidden py-12 px-4">
      <AnimatedBackground />

      <div className="w-full max-w-5xl z-10 flex gap-12 items-start">
        {/* Left Side: Info Panel */}
        <div className="hidden lg:flex flex-col flex-1 pt-4 pr-4">
          <div className="inline-flex items-center gap-2 px-4 py-2 rounded-full glass border-primary/20 text-sm font-medium mb-8 w-fit">
            <Sparkles className="h-4 w-4 text-primary" />
            <span className="text-muted-foreground">{t("plan_new.powered_by")}</span>
            <span className="font-bold text-foreground">Bonding</span>
          </div>
          <h1 className="text-5xl font-heading font-black mb-6 leading-tight">
            {t("plan_new.headline_1")}<br />
            <span className="text-transparent bg-clip-text bg-gradient-to-r from-primary via-secondary to-primary">
              {t("plan_new.headline_2")}
            </span>
            <br />{t("plan_new.headline_3")}
          </h1>
          <p className="text-muted-foreground text-lg mb-10 leading-relaxed">
            {t("plan_new.subtitle")}
          </p>
          <div className="space-y-5">
            {[
              { icon: Banknote, title: t("plan_new.feature_budget_title"), desc: t("plan_new.feature_budget_desc") },
              { icon: MapPin, title: t("plan_new.feature_venue_title"), desc: t("plan_new.feature_venue_desc") },
              { icon: Clock, title: t("plan_new.feature_timeline_title"), desc: t("plan_new.feature_timeline_desc") },
              { icon: Users, title: t("plan_new.feature_rsvp_title"), desc: t("plan_new.feature_rsvp_desc") },
            ].map(({ icon: Icon, title, desc }) => (
              <div key={title} className="flex items-start gap-4">
                <div className="h-10 w-10 rounded-xl bg-primary/15 flex items-center justify-center flex-shrink-0 mt-0.5">
                  <Icon className="h-5 w-5 text-primary" />
                </div>
                <div>
                  <p className="font-heading font-bold">{title}</p>
                  <p className="text-sm text-muted-foreground">{desc}</p>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Right Side: Form */}
        <div className="w-full lg:w-[520px]">
          <GlassCard className="p-8 border-white/10 shadow-2xl">
            <div className="mb-8">
              <h2 className="text-2xl font-heading font-bold mb-1">{t("plan_new.form_title")}</h2>
              <p className="text-muted-foreground text-sm">{t("plan_new.form_subtitle")}</p>
            </div>

            {freeLimitHit && (
              <div className="mb-6 p-4 bg-amber-500/10 border border-amber-500/20 rounded-xl flex items-start gap-3">
                <Crown className="h-5 w-5 text-amber-400 flex-shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold text-amber-400">{t("plan_new.limit_title")}</p>
                  <p className="text-sm text-amber-400/70 mt-0.5">{freeLimitMessage || t("plan_new.limit_desc")}</p>
                  <Button asChild size="sm" className="mt-3 bg-amber-500 hover:bg-amber-600 gap-1 h-8 text-xs">
                    <Link href="/profile?tab=subscription">
                      <Crown className="h-3 w-3" /> {t("plan_new.upgrade_pro")}
                    </Link>
                  </Button>
                </div>
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-5">
              {/* Budget Type Toggle */}
              <div className="space-y-2">
                <Label className="font-semibold">{t("plan_new.budget_type_label")}</Label>
                <div className="flex gap-2 p-1 rounded-xl bg-white/5 border border-white/10">
                  <button
                    type="button"
                    onClick={() => setBudgetType("total")}
                    className={`flex-1 py-2 px-3 rounded-lg text-sm font-semibold transition-all ${budgetType === "total" ? "bg-primary text-primary-foreground shadow-lg" : "text-muted-foreground hover:text-foreground"}`}
                  >
                    {t("plan_new.budget_type_total")}
                  </button>
                  <button
                    type="button"
                    onClick={() => setBudgetType("per_person")}
                    className={`flex-1 py-2 px-3 rounded-lg text-sm font-semibold transition-all ${budgetType === "per_person" ? "bg-primary text-primary-foreground shadow-lg" : "text-muted-foreground hover:text-foreground"}`}
                  >
                    {t("plan_new.budget_type_per_person")}
                  </button>
                </div>
              </div>

              {/* Budget */}
              <div className="space-y-1.5">
                <Label htmlFor="budget" className="font-semibold text-sm">
                  {budgetType === "total" ? t("plan_new.budget_label_total") : t("plan_new.budget_label_per_person")}
                </Label>
                <Input
                  id="budget" name="budget"
                  placeholder={budgetType === "total" ? t("plan_new.budget_placeholder_total") : t("plan_new.budget_placeholder_per_person")}
                  required value={formData.budget} onChange={handleChange}
                  className="h-11 bg-background/50 border-white/10 focus-visible:ring-primary/50"
                />
              </div>

              {/* Pax + Duration */}
              <div className="grid grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <Label htmlFor="pax" className="font-semibold text-sm">{t("plan_new.pax_label")}</Label>
                  <Input
                    id="pax" name="pax" type="number" placeholder={t("plan_new.pax_placeholder")} min="1" max="10000" required
                    value={formData.pax} onChange={handleChange}
                    className="h-11 bg-background/50 border-white/10 focus-visible:ring-primary/50"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="duration" className="font-semibold text-sm">{t("plan_new.duration_label")}</Label>
                  <Input
                    id="duration" name="duration" type="number" placeholder={t("plan_new.duration_placeholder")} min="1" max="7" required
                    value={formData.duration} onChange={handleChange}
                    className="h-11 bg-background/50 border-white/10 focus-visible:ring-primary/50"
                  />
                </div>
              </div>

              {/* Location & Date */}
              <div className="grid grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <Label htmlFor="location" className="font-semibold text-sm">{t("plan_new.location_label")}</Label>
                  <Input
                    id="location" name="location" placeholder={t("plan_new.location_placeholder")}
                    required value={formData.location} onChange={handleChange}
                    className="h-11 bg-background/50 border-white/10 focus-visible:ring-primary/50"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label htmlFor="eventDate" className="font-semibold text-sm">{t("plan_new.event_date_label")}</Label>
                  <Input
                    id="eventDate" name="eventDate" type="date" required
                    value={formData.eventDate} onChange={handleChange}
                    className="h-11 bg-background/50 border-white/10 focus-visible:ring-primary/50"
                  />
                </div>
              </div>

              {/* Requirements */}
              <div className="space-y-1.5">
                <Label htmlFor="requirements" className="font-semibold text-sm">
                  {t("plan_new.requirements_label")} <span className="text-muted-foreground font-normal">{t("plan_new.requirements_optional")}</span>
                </Label>
                <Input
                  id="requirements" name="requirements"
                  placeholder={t("plan_new.requirements_placeholder")}
                  value={formData.requirements} onChange={handleChange}
                  className="h-11 bg-background/50 border-white/10 focus-visible:ring-primary/50"
                />
              </div>

              {/* Favorites shortcuts */}
              {favorites.length > 0 && (
                <div className="space-y-2 pt-1">
                  <Label className="text-xs font-medium text-muted-foreground uppercase tracking-wider">{t("plan_new.add_from_favorites")}</Label>
                  <div className="flex gap-2 flex-wrap">
                    {favorites.map((fav, i) => (
                      <button
                        key={i} type="button"
                        onClick={() => appendFavoriteToRequirements(fav.name)}
                        className="inline-flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-full bg-rose-500/10 text-rose-400 border border-rose-500/20 hover:bg-rose-500/20 transition-colors"
                      >
                        <Heart className="h-3 w-3 fill-current" /> {fav.name}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <Button
                className="w-full h-12 text-base font-bold bg-primary text-primary-foreground hover:bg-primary/90 shadow-lg shadow-primary/20 hover:shadow-xl hover:shadow-primary/30 transition-all mt-2 gap-2"
                type="submit" disabled={loading || isLoading}
              >
                {loading ? (
                  <><Loader2 className="h-5 w-5 animate-spin" /> {t("plan_new.submit_loading")}</>
                ) : (
                  <><Sparkles className="h-5 w-5" /> {t("plan_new.submit")}</>
                )}
              </Button>
            </form>
          </GlassCard>
        </div>
      </div>
    </div>
  )
}
