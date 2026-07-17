"use client"

import Image from "next/image"
import Link from "next/link"
import { usePathname, useRouter } from "next/navigation"
import { useAuth } from "@/lib/auth-context"
import { useQuery } from "@tanstack/react-query"
import { API_BASE_URL } from "@/lib/api"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar"
import {
  Home, MapPin, Utensils, Dumbbell,
  Music, Briefcase, ChevronDown, LogOut, User, Settings,
  Heart, PlusCircle, FolderOpen, ShieldCheck, Crown
} from "lucide-react"
import { ModeToggle } from "@/components/mode-toggle"
import { LanguageSwitcher } from "@/components/language-switcher"
import { ChatbotBubble } from "@/components/chatbot-bubble"
import { useTranslation } from "react-i18next"

const NO_NAV_PATHS = ["/login", "/register"]

export default function AppShell({ children }: { children: React.ReactNode }) {
  const { user, isLoading, signOut } = useAuth()
  const pathname = usePathname()
  const router = useRouter()
  const { t } = useTranslation()

  const EXPLORE_CATEGORIES = [
    { label: t("nav.resort"), href: "/explore?type=resort", icon: Home },
    { label: t("nav.restaurant"), href: "/explore?type=restaurant", icon: Utensils },
    { label: t("nav.activity"), href: "/explore?type=activity", icon: Dumbbell },
    { label: t("nav.entertainment"), href: "/explore?type=entertainment", icon: Music },
    { label: t("nav.service"), href: "/explore?type=service", icon: Briefcase },
  ]

  const isPublicVote = pathname?.startsWith("/vote/")
  const hideNav = NO_NAV_PATHS.includes(pathname || "") || isPublicVote

  const { data: planStatus } = useQuery({
    queryKey: ["payments", "status"],
    queryFn: async () => {
      const res = await fetch(`${API_BASE_URL}/payments/status`, { credentials: "include" })
      if (!res.ok) throw new Error("Không thể tải trạng thái gói")
      return res.json() as Promise<{ plan: string; subscription_status: string | null }>
    },
    enabled: !!user && !hideNav,
    staleTime: 5 * 60 * 1000,
    retry: false,
  })
  const isPro = planStatus?.plan === "pro" && planStatus?.subscription_status === "active"

  if (hideNav) {
    return <>{children}</>
  }

  const initials = user?.full_name
    ? user.full_name.split(" ").map(n => n[0]).join("").slice(0, 2).toUpperCase()
    : user?.email?.slice(0, 2).toUpperCase() || "?"

  return (
    <div className="flex flex-col min-h-screen">
      {/* ─── Main Navbar (Floating Glass Pill) ────────────────────────── */}
      <div className="fixed top-4 left-0 right-0 z-50 flex justify-center px-4 pointer-events-none">
        <header className="pointer-events-auto glass w-full max-w-5xl rounded-full px-4 h-16 flex items-center justify-between shadow-xl dark:shadow-primary/5">
          {/* Logo */}
          <Link href="/" className="flex items-center gap-2 mr-6 group">
            <div className="relative h-10 w-10 flex-shrink-0">
              <Image
                src="/logoBonding.webp"
                alt="Bonding Logo"
                fill
                className="object-contain drop-shadow-sm group-hover:scale-110 group-hover:rotate-3 transition-transform duration-300"
              />
            </div>
            <span className="text-xl font-heading font-bold tracking-tight text-primary group-hover:text-glow transition-all">Bonding</span>
          </Link>

          {/* Category Nav */}
          <nav className="hidden md:flex items-center gap-1">
            <DropdownMenu>
              <DropdownMenuTrigger className="inline-flex items-center justify-center whitespace-nowrap rounded-full text-sm font-medium transition-all hover:bg-white/50 hover:shadow-sm dark:hover:bg-slate-800/50 h-10 px-4 gap-1.5 outline-none focus-visible:ring-1 focus-visible:ring-ring">
                <MapPin className="h-4 w-4 text-primary" />
                {t("nav.explore")}
                <ChevronDown className="h-3.5 w-3.5 opacity-60" />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="center" className="w-48 glass rounded-2xl border-white/20 p-2">
                {EXPLORE_CATEGORIES.map(cat => (
                  <DropdownMenuItem
                    key={cat.href}
                    className="flex items-center gap-2 cursor-pointer rounded-xl hover:bg-primary/10 transition-colors"
                    onClick={() => router.push(cat.href)}
                  >
                    <div className="p-1.5 bg-primary/10 rounded-md text-primary">
                      <cat.icon className="h-4 w-4" />
                    </div>
                    <span className="font-medium">{cat.label}</span>
                  </DropdownMenuItem>
                ))}
                <DropdownMenuSeparator className="bg-border/50 my-1" />
                <DropdownMenuItem
                  className="flex items-center gap-2 cursor-pointer rounded-xl hover:bg-red-500/10 transition-colors"
                  onClick={() => router.push("/explore")}
                >
                  <div className="p-1.5 bg-red-500/10 rounded-md text-red-500">
                    <Heart className="h-4 w-4" />
                  </div>
                  <span className="font-medium">{t("nav.favorites")}</span>
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>

            {user && (
              <Button asChild variant="ghost" className="rounded-full text-sm h-10 px-4 gap-1.5 hover:bg-white/50 dark:hover:bg-slate-800/50">
                <Link href="/dashboard">
                  <FolderOpen className="h-4 w-4 text-secondary" />
                  {t("nav.dashboard")}
                </Link>
              </Button>
            )}

            <Button asChild variant="ghost" className="rounded-full text-sm h-10 px-4 gap-1.5 hover:bg-amber-50 dark:hover:bg-amber-900/20 text-amber-600 dark:text-amber-400">
              <Link href="/pricing">
                <Crown className="h-4 w-4" />
                {t("nav.pro")}
              </Link>
            </Button>
          </nav>

          {/* Right Section */}
          <div className="flex items-center gap-2">
            {user && (
              <Button asChild className="hidden sm:flex rounded-full h-9 px-4 bg-primary hover:bg-primary/90 text-primary-foreground shadow-lg shadow-primary/25 hover:-translate-y-0.5 transition-all">
                <Link href="/plan/new">
                  <PlusCircle className="h-4 w-4 mr-1.5" />
                  {t("nav.create")}
                </Link>
              </Button>
            )}

            <LanguageSwitcher />
            <ModeToggle />

            {/* Auth Section */}
            {isLoading ? null : user ? (
              <DropdownMenu>
                <DropdownMenuTrigger className="flex items-center gap-2 rounded-full hover:bg-white/50 dark:hover:bg-slate-800/50 p-1 pl-3 transition-all outline-none cursor-pointer border border-transparent hover:border-border/50">
                  <span className="text-sm font-medium hidden md:block max-w-[100px] truncate">
                    {user.full_name || user.email}
                  </span>
                  <Avatar className="h-8 w-8 ring-2 ring-background">
                    <AvatarImage src={user.avatar_url || ""} />
                    <AvatarFallback className="bg-gradient-to-br from-primary to-secondary text-white text-xs font-bold">
                      {initials}
                    </AvatarFallback>
                  </Avatar>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-56 glass rounded-2xl border-white/20 p-2 mt-2">
                  <div className="px-2 py-2.5 mb-1">
                    <p className="text-sm font-bold truncate">{user.full_name || t("common.user_fallback")}</p>
                    <p className="text-xs text-muted-foreground truncate">{user.email}</p>
                    <div className={`mt-2 inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider ${isPro ? "bg-amber-400/20 text-amber-600" : "bg-primary/20 text-primary"}`}>
                      {isPro ? t("nav.pro_plan") : t("nav.free_plan")}
                    </div>
                  </div>
                  <DropdownMenuSeparator className="bg-border/50 mb-1" />
                  <DropdownMenuItem className="cursor-pointer rounded-xl font-medium" onClick={() => router.push("/profile")}>
                    <User className="h-4 w-4 mr-2 text-muted-foreground" /> {t("nav.profile")}
                  </DropdownMenuItem>
                  <DropdownMenuItem className="cursor-pointer rounded-xl font-medium" onClick={() => router.push("/profile?tab=settings")}>
                    <Settings className="h-4 w-4 mr-2 text-muted-foreground" /> {t("nav.settings")}
                  </DropdownMenuItem>
                  {user?.is_platform_admin && (
                    <DropdownMenuItem className="cursor-pointer rounded-xl font-medium text-violet-500" onClick={() => router.push("/admin")}>
                      <ShieldCheck className="h-4 w-4 mr-2" /> {t("nav.admin")}
                    </DropdownMenuItem>
                  )}
                  <DropdownMenuSeparator className="bg-border/50 my-1" />
                  <DropdownMenuItem onClick={signOut} className="text-red-500 cursor-pointer rounded-xl font-medium hover:bg-red-500/10 focus:text-red-500">
                    <LogOut className="h-4 w-4 mr-2" /> {t("nav.logout")}
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            ) : (
              <div className="flex items-center gap-2">
                <Button asChild variant="ghost" className="rounded-full text-sm h-9 px-4 font-medium hidden sm:flex">
                  <Link href="/login">{t("nav.login")}</Link>
                </Button>
                <Button asChild className="rounded-full h-9 px-5 bg-foreground text-background hover:bg-foreground/90 font-medium shadow-md">
                  <Link href="/register">{t("nav.register")}</Link>
                </Button>
              </div>
            )}
          </div>
        </header>
      </div>

      {/* ─── Page Content ────────────────────────────────────── */}
      {/* pt-[88px]: navbar is fixed top-4 (16px) + h-16 (64px) + 8px buffer = 88px */}
      <main className="flex-1 pt-[88px]">{children}</main>

      {/* ─── ChatBot Bubble ────────────────────────────────────── */}
      <ChatbotBubble pageContext={pathname || undefined} />

      {/* ─── Footer ──────────────────────────────────────────── */}
      <footer className="border-t bg-white dark:bg-slate-900 py-6 mt-auto">
        <div className="container mx-auto px-4 flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-gray-400">
          <div className="flex items-center gap-2">
            <div className="relative h-10 w-10 flex-shrink-0">
              <Image src="/logoBonding.webp" alt="Bonding" fill className="object-contain" />
            </div>
            <span>© 2026 Bonding. {t("footer.rights")}</span>
          </div>
          <div className="flex gap-4">
            <Link href="#" className="hover:text-gray-600">{t("footer.policy")}</Link>
            <Link href="#" className="hover:text-gray-600">{t("footer.support")}</Link>
          </div>
        </div>
      </footer>
    </div>
  )
}
