"use client"

import Image from "next/image"
import Link from "next/link"
import { usePathname, useRouter } from "next/navigation"
import { useAuth } from "@/lib/auth-context"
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

const EXPLORE_CATEGORIES = [
  { label: "Nghỉ dưỡng", href: "/explore?type=resort", icon: Home },
  { label: "Ăn uống", href: "/explore?type=restaurant", icon: Utensils },
  { label: "Vui chơi", href: "/explore?type=activity", icon: Dumbbell },
  { label: "Giải trí", href: "/explore?type=entertainment", icon: Music },
  { label: "Dịch vụ", href: "/explore?type=service", icon: Briefcase },
]

const NO_NAV_PATHS = ["/login", "/register"]

export default function AppShell({ children }: { children: React.ReactNode }) {
  const { user, isLoading, signOut } = useAuth()
  const pathname = usePathname()
  const router = useRouter()

  const isPublicVote = pathname?.startsWith("/vote/")
  const hideNav = NO_NAV_PATHS.includes(pathname || "") || isPublicVote

  if (hideNav) {
    return <>{children}</>
  }

  const initials = user?.full_name
    ? user.full_name.split(" ").map(n => n[0]).join("").slice(0, 2).toUpperCase()
    : user?.email?.slice(0, 2).toUpperCase() || "?"

  return (
    <div className="flex flex-col min-h-screen">
      {/* ─── Main Navbar ─────────────────────────────────────── */}
      <header className="sticky top-0 z-50 w-full border-b bg-white/90 dark:bg-slate-900/90 backdrop-blur supports-[backdrop-filter]:bg-white/60">
        <div className="container mx-auto px-4 h-20 flex items-center gap-5">

          {/* Logo */}
          <Link href="/" className="flex items-center gap-2.5 mr-6 flex-shrink-0 group">
            <div className="relative h-20 w-20 flex-shrink-0">
              <Image
                src="/logoBonding.webp"
                alt="Bonding Logo"
                fill
                className="object-contain drop-shadow-sm group-hover:scale-110 transition-transform duration-200"
              />
            </div>
            <span className="text-3xl font-extrabold tracking-tight text-[#1a6e2e] group-hover:text-[#22883a] transition-colors">Bonding</span>
          </Link>

          {/* Category Nav */}
          <nav className="hidden md:flex items-center gap-1">
            <DropdownMenu>
              <DropdownMenuTrigger className="inline-flex items-center justify-center whitespace-nowrap rounded-md text-base font-medium transition-colors hover:bg-slate-100 hover:text-slate-900 h-11 px-4 gap-1.5 outline-none focus-visible:ring-1 focus-visible:ring-ring dark:hover:bg-slate-800 dark:hover:text-slate-100">
                <MapPin className="h-4 w-4" />
                Địa điểm
                <ChevronDown className="h-3.5 w-3.5 opacity-60" />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" className="w-48">
                {EXPLORE_CATEGORIES.map(cat => (
                  <DropdownMenuItem
                    key={cat.href}
                    className="flex items-center gap-2 cursor-pointer"
                    onClick={() => router.push(cat.href)}
                  >
                    <cat.icon className="h-4 w-4" />
                    {cat.label}
                  </DropdownMenuItem>
                ))}
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  className="flex items-center gap-2 cursor-pointer"
                  onClick={() => router.push("/explore")}
                >
                  <Heart className="h-4 w-4 text-red-500" />
                  Yêu thích
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>

            {user && (
              <Button asChild variant="ghost" className="gap-1.5 text-base h-11 px-4">
                <Link href="/dashboard">
                  <FolderOpen className="h-4 w-4" />
                  Dự án của tôi
                </Link>
              </Button>
            )}

            <Button asChild variant="ghost" className="gap-1.5 text-base h-11 px-4 text-emerald-700 hover:text-emerald-800 hover:bg-emerald-50">
              <Link href="/pricing">
                <Crown className="h-4 w-4" />
                Bảng giá
              </Link>
            </Button>
          </nav>

          {/* Spacer */}
          <div className="flex-1" />

          {/* CTA */}
          {user && (
            <Button asChild className="gap-1.5 hidden sm:flex">
              <Link href="/plan/new">
                <PlusCircle className="h-4 w-4" />
                Tạo kế hoạch
              </Link>
            </Button>
          )}

          <ModeToggle />

          {/* Auth Section */}
          {isLoading ? null : user ? (
            <DropdownMenu>
              <DropdownMenuTrigger className="flex items-center gap-2 rounded-full hover:bg-slate-100 dark:hover:bg-slate-800 p-1.5 transition-colors outline-none cursor-pointer focus-visible:ring-1 focus-visible:ring-ring">
                <Avatar className="h-9 w-9">
                  <AvatarImage src={user.avatar_url || ""} />
                  <AvatarFallback className="bg-primary text-white text-sm font-bold">
                    {initials}
                  </AvatarFallback>
                </Avatar>
                <span className="text-base font-medium hidden md:block max-w-[140px] truncate">
                  {user.full_name || user.email}
                </span>
                <ChevronDown className="h-3.5 w-3.5 opacity-60" />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-52">
                <div className="px-3 py-2 border-b mb-1">
                  <p className="text-sm font-semibold truncate">{user.full_name || "Người dùng"}</p>
                  <p className="text-xs text-gray-500 truncate">{user.email}</p>
                  <span className="inline-block mt-1 text-xs bg-green-100 text-green-700 rounded-full px-2 py-0.5 font-medium">
                    Gói Free
                  </span>
                </div>
                <DropdownMenuItem
                  className="flex items-center gap-2 cursor-pointer"
                  onClick={() => router.push("/profile")}
                >
                  <User className="h-4 w-4" /> Hồ sơ cá nhân
                </DropdownMenuItem>
                <DropdownMenuItem
                  className="flex items-center gap-2 cursor-pointer"
                  onClick={() => router.push("/profile?tab=settings")}
                >
                  <Settings className="h-4 w-4" /> Cài đặt
                </DropdownMenuItem>
                {user?.role === "admin" && (
                  <>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem
                      className="flex items-center gap-2 cursor-pointer text-violet-700 font-medium"
                      onClick={() => router.push("/admin")}
                    >
                      <ShieldCheck className="h-4 w-4" /> Admin Dashboard
                    </DropdownMenuItem>
                  </>
                )}
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  onClick={signOut}
                  className="text-red-600 flex items-center gap-2 cursor-pointer"
                >
                  <LogOut className="h-4 w-4" /> Đăng xuất
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          ) : (
            <div className="flex items-center gap-2">
              <Button asChild variant="ghost">
                <Link href="/login">Đăng nhập</Link>
              </Button>
              <Button asChild>
                <Link href="/register">Đăng ký</Link>
              </Button>
            </div>
          )}
        </div>
      </header>

      {/* ─── Page Content ────────────────────────────────────── */}
      <main className="flex-1">{children}</main>

      {/* ─── Footer ──────────────────────────────────────────── */}
      <footer className="border-t bg-white dark:bg-slate-900 py-6 mt-auto">
        <div className="container mx-auto px-4 flex flex-col sm:flex-row items-center justify-between gap-2 text-xs text-gray-400">
          <div className="flex items-center gap-2">
            <div className="relative h-10 w-10 flex-shrink-0">
              <Image src="/logoBonding.webp" alt="Bonding" fill className="object-contain" />
            </div>
            <span>© 2026 Bonding. Mọi quyền được bảo lưu.</span>
          </div>
          <div className="flex gap-4">
            <Link href="#" className="hover:text-gray-600">Chính sách</Link>
            <Link href="#" className="hover:text-gray-600">Hỗ trợ</Link>
          </div>
        </div>
      </footer>
    </div>
  )
}
