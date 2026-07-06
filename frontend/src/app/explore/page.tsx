"use client"

import { useState, useEffect, Suspense } from "react"
import { useSearchParams } from "next/navigation"
import Link from "next/link"
import { searchVenues, getMyFavorites, addFavorite, removeFavorite } from "@/lib/api"
import { useAuth } from "@/lib/auth-context"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  Loader2, Heart, MapPin, Star, Search, Users,
  Building2, Utensils, Dumbbell, Music, Briefcase
} from "lucide-react"
import { useToast } from "@/hooks/use-toast"

const CATEGORY_MAP: Record<string, {
  label: string; query: string; icon: any;
  gradient: string; cardBg: string; textColor: string;
  venueTypes: string[];
}> = {
  resort:        { label: "Nghỉ dưỡng",         query: "resort khách sạn nghỉ dưỡng",       icon: Building2, gradient: "from-blue-500 to-indigo-500",   cardBg: "from-blue-50 to-indigo-100",   textColor: "text-blue-600", venueTypes: ["resort", "hotel", "homestay"] },
  restaurant:    { label: "Ăn uống",             query: "nhà hàng quán ăn buffet",            icon: Utensils,  gradient: "from-orange-500 to-amber-500",  cardBg: "from-orange-50 to-amber-100",  textColor: "text-orange-600", venueTypes: ["restaurant", "cafe", "street_food", "bar"] },
  activity:      { label: "Vui chơi",            query: "khu vui chơi hoạt động ngoài trời", icon: Dumbbell,  gradient: "from-emerald-500 to-teal-500",  cardBg: "from-emerald-50 to-teal-100",  textColor: "text-emerald-600", venueTypes: ["outdoor", "travel", "entertainment"] },
  entertainment: { label: "Giải trí",            query: "giải trí karaoke spa massage",       icon: Music,     gradient: "from-violet-500 to-purple-500", cardBg: "from-violet-50 to-purple-100", textColor: "text-violet-600", venueTypes: ["karaoke", "spa", "entertainment"] },
  service:       { label: "Dịch vụ",             query: "dịch vụ sự kiện tổ chức",           icon: Briefcase, gradient: "from-slate-500 to-gray-600",    cardBg: "from-slate-50 to-gray-100",    textColor: "text-slate-600", venueTypes: ["service"] },
  favorites:     { label: "Yêu thích của tôi",   query: "",                                   icon: Heart,     gradient: "from-rose-500 to-pink-500",     cardBg: "from-rose-50 to-pink-100",     textColor: "text-rose-600", venueTypes: [] },
}

const CITIES = ["Hồ Chí Minh", "Hà Nội", "Đà Nẵng", "Nha Trang", "Phan Thiết", "Đà Lạt", "Phú Quốc"]

function SkeletonCard() {
  return (
    <div className="bg-white border border-gray-100 rounded-2xl overflow-hidden">
      <div className="h-48 bg-gray-100 animate-pulse" />
      <div className="p-4 space-y-3">
        <div className="h-4 bg-gray-100 rounded-full animate-pulse w-3/4" />
        <div className="h-3 bg-gray-100 rounded-full animate-pulse w-1/2" />
        <div className="h-3 bg-gray-100 rounded-full animate-pulse w-1/3" />
        <div className="flex justify-between items-center pt-1">
          <div className="h-3 bg-gray-100 rounded-full animate-pulse w-1/4" />
          <div className="h-8 bg-gray-100 rounded-lg animate-pulse w-1/3" />
        </div>
      </div>
    </div>
  )
}

function ExploreContent() {
  const searchParams = useSearchParams()
  const { user } = useAuth()
  const { toast } = useToast()

  const typeParam = searchParams.get("type") || "resort"
  const cat = CATEGORY_MAP[typeParam] || CATEGORY_MAP.resort
  const CatIcon = cat.icon

  const [venues, setVenues] = useState<any[]>([])
  const [favorites, setFavorites] = useState<Set<string>>(new Set())
  const [loading, setLoading] = useState(true)
  const [searchQuery, setSearchQuery] = useState(cat.query)
  const [city, setCity] = useState("Hồ Chí Minh")
  const [debugError, setDebugError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    setSearchQuery(cat.query)
    doSearch(cat.query, city, cat.venueTypes, () => cancelled)
    if (user) {
      getMyFavorites().then((fav: any[]) => {
        if (cancelled) return
        setFavorites(new Set(fav.map((v: any) => String(v.id))))
      }).catch(() => {})
    }
    return () => { cancelled = true }
  }, [typeParam, user])

  const doSearch = async (q: string, c: string, vTypes?: string[], isStale?: () => boolean) => {
    if (typeParam === "favorites") {
      setLoading(true)
      try {
        const fav = await getMyFavorites()
        if (isStale?.()) return
        setVenues(fav)
        setFavorites(new Set(fav.map((v: any) => String(v.id))))
      } catch (e: any) {
        if (isStale?.()) return
        setVenues([]); setDebugError(String(e))
      }
      finally { if (!isStale?.()) setLoading(false) }
      return
    }
    setLoading(true)
    setDebugError(null)
    try {
      const res = await searchVenues(q || "địa điểm du lịch", c, vTypes)
      console.log("[Explore] searchVenues response:", res)
      if (isStale?.()) return
      setVenues(res.map((r: any) => r.venue || r))
    } catch (e: any) {
      console.error("[Explore] searchVenues error:", e)
      if (isStale?.()) return
      setDebugError(String(e))
      setVenues([])
    }
    finally { if (!isStale?.()) setLoading(false) }
  }

  const toggleFavorite = async (venueId: string) => {
    if (!user) { toast({ title: "Vui lòng đăng nhập để lưu yêu thích" }); return }
    try {
      if (favorites.has(venueId)) {
        await removeFavorite(venueId)
        setFavorites(prev => { const s = new Set(prev); s.delete(venueId); return s })
        toast({ title: "Đã bỏ yêu thích" })
      } else {
        await addFavorite(venueId)
        setFavorites(prev => new Set(prev).add(venueId))
        toast({ title: "Đã thêm vào yêu thích ❤️" })
      }
    } catch (e: any) {
      toast({ title: "Lỗi", description: e.message, variant: "destructive" })
    }
  }

  return (
    <div>
      {/* ─── Category Hero Header ─── */}
      <div className={`bg-gradient-to-br ${cat.gradient} py-10 px-4`}>
        <div className="container mx-auto max-w-6xl">
          <div className="flex items-center gap-4">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-white/20 backdrop-blur-sm">
              <CatIcon className="h-7 w-7 text-white" />
            </div>
            <div>
              <h1 className="text-2xl font-extrabold text-white">{cat.label}</h1>
              <p className="text-white/70 text-sm mt-0.5">Khám phá và lưu địa điểm để dùng khi lên kế hoạch</p>
            </div>
          </div>
        </div>
      </div>

      <div className="container mx-auto py-8 px-4 max-w-6xl">
        {/* ─── Category Tabs ─── */}
        <div className="flex gap-2 flex-wrap mb-7">
          {Object.entries(CATEGORY_MAP).map(([key, c]) => {
            const Icon = c.icon
            const active = typeParam === key
            return (
              <Link key={key} href={`/explore?type=${key}`}>
                <button className={`inline-flex items-center gap-2 px-4 py-2 rounded-full text-sm font-semibold border transition-all ${
                  active
                    ? "bg-primary text-white border-primary shadow-sm"
                    : "bg-white hover:bg-gray-50 border-gray-200 text-gray-600 hover:border-gray-300"
                }`}>
                  <Icon className="h-3.5 w-3.5" />
                  {c.label}
                </button>
              </Link>
            )
          })}
        </div>

        {/* ─── Search Bar ─── */}
        {typeParam !== "favorites" && (
          <div className="flex gap-2 mb-8 bg-white border border-gray-200 rounded-2xl p-3 shadow-sm">
            <div className="relative flex-1">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
              <Input
                className="pl-9 border-0 shadow-none focus-visible:ring-0 bg-transparent text-base"
                value={searchQuery}
                onChange={e => setSearchQuery(e.target.value)}
                placeholder="Tìm địa điểm..."
                onKeyDown={e => e.key === "Enter" && doSearch(searchQuery, city, cat.venueTypes)}
              />
            </div>
            <div className="w-px bg-gray-200 self-stretch my-1" />
            <div className="relative flex items-center">
              <MapPin className="absolute left-3 h-4 w-4 text-gray-400 pointer-events-none" />
              <select
                value={city}
                onChange={e => { setCity(e.target.value); doSearch(searchQuery, e.target.value, cat.venueTypes) }}
                className="appearance-none pl-9 pr-8 py-2 text-sm font-medium bg-transparent border-0 outline-none cursor-pointer text-gray-700"
              >
                {CITIES.map(c => <option key={c}>{c}</option>)}
              </select>
            </div>
            <Button onClick={() => doSearch(searchQuery, city, cat.venueTypes)} className="gap-1.5 rounded-xl px-5">
              <Search className="h-4 w-4" /> Tìm
            </Button>
          </div>
        )}

        {/* ─── Results ─── */}
        {loading ? (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 6 }).map((_, i) => <SkeletonCard key={i} />)}
          </div>
        ) : venues.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-24 text-center">
            <div className={`h-20 w-20 rounded-full bg-gradient-to-br ${cat.gradient} flex items-center justify-center mb-5 opacity-20`}>
              <CatIcon className="h-10 w-10 text-white" />
            </div>
            <p className="font-semibold text-lg text-gray-700 mb-1">Không tìm thấy địa điểm nào</p>
            <p className="text-sm text-gray-400">Thử tìm kiếm với từ khoá khác hoặc chọn thành phố khác</p>
            {debugError && (
              <p className="mt-4 text-xs text-red-500 bg-red-50 border border-red-200 rounded-lg px-4 py-2 max-w-md break-all">
                Debug: {debugError}
              </p>
            )}
          </div>
        ) : (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {venues.map((venue: any) => {
              const vid = String(venue.id)
              const isFav = favorites.has(vid)
              return (
                <div key={vid} className="bg-white border border-gray-100 rounded-2xl overflow-hidden hover:shadow-lg hover:-translate-y-0.5 transition-all duration-200 group">
                  {/* Image */}
                  <div className={`h-48 bg-gradient-to-br ${cat.cardBg} relative`}>
                    {venue.image_urls?.[0] ? (
                      <img src={venue.image_urls[0]} alt={venue.name} className="w-full h-full object-cover" />
                    ) : (
                      <div className="w-full h-full flex items-center justify-center">
                        <CatIcon className={`h-10 w-10 opacity-20 ${cat.textColor}`} />
                      </div>
                    )}
                    {/* Favorite button */}
                    <button
                      onClick={() => toggleFavorite(vid)}
                      className="absolute top-3 right-3 h-9 w-9 rounded-full bg-white/90 backdrop-blur flex items-center justify-center shadow-md hover:scale-110 transition-transform"
                    >
                      <Heart className={`h-4 w-4 transition-colors ${isFav ? "fill-red-500 text-red-500" : "text-gray-400"}`} />
                    </button>
                    {/* Rating badge */}
                    {venue.avg_rating && (
                      <div className="absolute bottom-3 left-3 flex items-center gap-1 bg-white/90 backdrop-blur rounded-full px-2.5 py-1 shadow-sm">
                        <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" />
                        <span className="text-xs font-bold text-gray-700">{venue.avg_rating.toFixed(1)}</span>
                      </div>
                    )}
                  </div>

                  {/* Info */}
                  <div className="p-4">
                    <Link href={`/venue/${vid}`} className="font-bold text-base group-hover:text-primary transition-colors line-clamp-1 mb-1 block">
                      {venue.name}
                    </Link>

                    <p className="text-sm text-gray-500 flex items-center gap-1.5 mb-3">
                      <MapPin className="h-3.5 w-3.5 flex-shrink-0" />
                      {venue.district ? `${venue.district}, ${venue.city}` : venue.city}
                    </p>

                    <div className="flex items-center justify-between">
                      <div>
                        {venue.price_per_person ? (
                          <p className="text-sm font-semibold text-gray-800">
                            ~{venue.price_per_person.toLocaleString()}
                            <span className="text-xs font-normal text-gray-400">đ/người</span>
                          </p>
                        ) : (
                          <p className="text-xs text-gray-400">Liên hệ báo giá</p>
                        )}
                        {venue.capacity_max && (
                          <p className="text-xs text-gray-400 flex items-center gap-1 mt-0.5">
                            <Users className="h-3 w-3" /> Tối đa {venue.capacity_max} người
                          </p>
                        )}
                      </div>
                      <Button asChild size="sm" variant="outline" className="rounded-xl text-sm">
                        <Link href={`/venue/${vid}`}>Xem chi tiết</Link>
                      </Button>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}

export default function ExplorePage() {
  return (
    <Suspense fallback={
      <div>
        <div className="h-[120px] bg-gradient-to-br from-blue-500 to-indigo-500 animate-pulse" />
        <div className="container mx-auto py-8 px-4 max-w-6xl">
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 6 }).map((_, i) => <SkeletonCard key={i} />)}
          </div>
        </div>
      </div>
    }>
      <ExploreContent />
    </Suspense>
  )
}
