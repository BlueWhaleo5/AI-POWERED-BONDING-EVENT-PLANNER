"use client"

import { useState, useEffect, useRef, Suspense } from "react"
import { useSearchParams } from "next/navigation"
import Link from "next/link"
import { searchVenues, getMyFavorites, addFavorite, removeFavorite } from "@/lib/api"
import { useAuth } from "@/lib/auth-context"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { AnimatedBackground } from "@/components/ui/animated-background"
import {
  Loader2, Heart, MapPin, Star, Search, Users,
  Building2, Utensils, Dumbbell, Music, Briefcase, SlidersHorizontal
} from "lucide-react"
import { useToast } from "@/hooks/use-toast"
import { useTranslation } from "react-i18next"
import { getVenueName } from "@/lib/utils"

const CATEGORY_MAP: Record<string, {
  navKey: string; query: string; icon: any;
  gradient: string; cardBg: string; textColor: string;
  venueTypes: string[];
  accentColor: string;
}> = {
  resort:        { navKey: "resort",        query: "resort khách sạn nghỉ dưỡng",       icon: Building2, gradient: "from-blue-500 to-indigo-600",   cardBg: "from-blue-500/10 to-indigo-600/10",   textColor: "text-blue-500",   accentColor: "blue",    venueTypes: ["resort", "hotel", "homestay"] },
  restaurant:    { navKey: "restaurant",     query: "nhà hàng quán ăn buffet",            icon: Utensils,  gradient: "from-orange-500 to-amber-500",   cardBg: "from-orange-500/10 to-amber-500/10",  textColor: "text-orange-500", accentColor: "orange",  venueTypes: ["restaurant", "cafe", "street_food", "bar"] },
  activity:      { navKey: "activity",       query: "khu vui chơi hoạt động ngoài trời", icon: Dumbbell,  gradient: "from-emerald-500 to-teal-500",   cardBg: "from-emerald-500/10 to-teal-500/10",  textColor: "text-emerald-500",accentColor: "emerald", venueTypes: ["tourist_attraction", "park", "amusement_center", "children's_amusement_center", "amusement_park", "theme_park", "water_park", "recreation_center", "playground", "sports_complex", "camping_farm", "scenic_spot"] },
  entertainment: { navKey: "entertainment",  query: "giải trí karaoke bar câu lạc bộ",    icon: Music,     gradient: "from-violet-500 to-purple-600",  cardBg: "from-violet-500/10 to-purple-600/10", textColor: "text-violet-500", accentColor: "violet",  venueTypes: ["karaoke_bar", "lounge_bar", "bar", "cocktail_bar", "night_club", "live_music_bar", "sports_bar", "video_karaoke", "movie_theater"] },
  service:       { navKey: "service",        query: "dịch vụ sự kiện tổ chức",           icon: Briefcase, gradient: "from-slate-500 to-slate-700",    cardBg: "from-slate-500/10 to-slate-700/10",   textColor: "text-slate-400",  accentColor: "slate",   venueTypes: ["service"] },
  favorites:     { navKey: "favorites",      query: "",                                   icon: Heart,     gradient: "from-rose-500 to-pink-600",      cardBg: "from-rose-500/10 to-pink-600/10",     textColor: "text-rose-500",   accentColor: "rose",    venueTypes: [] },
}

const CATEGORY_AMENITIES: Record<string, string[]> = {
  resort: ["pool", "bbq", "karaoke", "parking", "wifi", "view", "kitchen", "air_conditioning"],
  restaurant: ["private_room", "outdoor", "parking", "vat_invoice", "karaoke", "projector", "gala_party", "playground"],
  activity: ["grass_field", "water_sports", "camping", "bus_parking", "campfire", "outdoor"],
  entertainment: ["vip_room", "live_music", "bar_counter", "overnight", "parking"],
}

function SkeletonCard() {
  return (
    <div className="glass rounded-2xl overflow-hidden border border-white/5 animate-pulse">
      <div className="h-48 bg-white/5" />
      <div className="p-4 space-y-3">
        <div className="h-4 bg-white/10 rounded-full w-3/4" />
        <div className="h-3 bg-white/5 rounded-full w-1/2" />
        <div className="h-3 bg-white/5 rounded-full w-1/3" />
        <div className="flex justify-between items-center pt-1">
          <div className="h-3 bg-white/5 rounded-full w-1/4" />
          <div className="h-8 bg-white/10 rounded-lg w-1/3" />
        </div>
      </div>
    </div>
  )
}

function ExploreContent() {
  const searchParams = useSearchParams()
  const { user } = useAuth()
  const { toast } = useToast()
  const { t, i18n } = useTranslation()

  const CITIES = [
    t("explore.city_hcm"), t("explore.city_hanoi"), t("explore.city_danang"),
    t("explore.city_nhatrang"), t("explore.city_phanthiet"), t("explore.city_dalat"),
    t("explore.city_phuquoc"),
  ]

  const typeParam = searchParams.get("type") || "resort"
  const cat = CATEGORY_MAP[typeParam] || CATEGORY_MAP.resort
  const catLabel = t(`nav.${cat.navKey}`)
  const CatIcon = cat.icon

  const [venues, setVenues] = useState<any[]>([])
  const [favorites, setFavorites] = useState<Set<string>>(new Set())
  const [loading, setLoading] = useState(true)
  const [searchQuery, setSearchQuery] = useState(cat.query)
  const [city, setCity] = useState(CITIES[0])
  const [selectedAmenities, setSelectedAmenities] = useState<string[]>([])
  const [debugError, setDebugError] = useState<string | null>(null)

  // Every doSearch() call claims the next sequence number and only applies
  // its result if it's still the most recent call by the time it resolves —
  // guards against out-of-order responses (e.g. rapidly toggling two
  // amenity filters, where a broader/slower first request could otherwise
  // resolve after a narrower/faster second one and overwrite it with stale
  // results). Previously only the category-switch effect had this guard;
  // every other trigger (Enter, search button, city change, amenity toggle,
  // clear filter) had none.
  const searchSeqRef = useRef(0)

  useEffect(() => {
    let cancelled = false
    setSearchQuery(cat.query)
    setSelectedAmenities([])
    doSearch(cat.query, city, cat.venueTypes, [])
    if (user) {
      getMyFavorites().then((fav: any[]) => {
        if (cancelled) return
        setFavorites(new Set(fav.map((v: any) => String(v.id))))
      }).catch(() => {})
    }
    return () => { cancelled = true }
  }, [typeParam, user])

  const doSearch = async (q: string, c: string, vTypes?: string[], amens?: string[]) => {
    const seq = ++searchSeqRef.current
    const isStale = () => searchSeqRef.current !== seq

    if (typeParam === "favorites") {
      setLoading(true)
      try {
        const fav = await getMyFavorites()
        if (isStale()) return
        setVenues(fav)
        setFavorites(new Set(fav.map((v: any) => String(v.id))))
      } catch (e: any) {
        if (isStale()) return
        setVenues([]); setDebugError(String(e))
      }
      finally { if (!isStale()) setLoading(false) }
      return
    }
    setLoading(true)
    setDebugError(null)
    try {
      const res = await searchVenues(q || "địa điểm du lịch", c, vTypes, amens ?? selectedAmenities)
      if (isStale()) return
      setVenues(res.map((r: any) => r.venue || r))
    } catch (e: any) {
      if (isStale()) return
      setDebugError(String(e))
      setVenues([])
    }
    finally { if (!isStale()) setLoading(false) }
  }

  const toggleAmenity = (amenityId: string) => {
    const nextAmens = selectedAmenities.includes(amenityId)
      ? selectedAmenities.filter(a => a !== amenityId)
      : [...selectedAmenities, amenityId]
    setSelectedAmenities(nextAmens)
    doSearch(searchQuery, city, cat.venueTypes, nextAmens)
  }

  const toggleFavorite = async (venueId: string) => {
    if (!user) { toast({ title: t("explore.login_required_favorite") }); return }
    try {
      if (favorites.has(venueId)) {
        await removeFavorite(venueId)
        setFavorites(prev => { const s = new Set(prev); s.delete(venueId); return s })
        toast({ title: t("explore.removed_favorite") })
      } else {
        await addFavorite(venueId)
        setFavorites(prev => new Set(prev).add(venueId))
        toast({ title: t("explore.added_favorite") })
      }
    } catch (e: any) {
      toast({ title: t("explore.error"), description: e.message, variant: "destructive" })
    }
  }

  return (
    <div>
      {/* ─── Hero Header ─── */}
      <div className={`relative overflow-hidden bg-gradient-to-br ${cat.gradient} py-16 px-4`}>
        <div className="absolute inset-0 bg-black/20" />
        <div className="absolute -top-24 -right-24 w-96 h-96 rounded-full bg-white/5 blur-3xl" />
        <div className="absolute -bottom-12 -left-12 w-64 h-64 rounded-full bg-white/5 blur-3xl" />
        <div className="relative container mx-auto max-w-6xl">
          <div className="flex items-center gap-5">
            <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-white/20 backdrop-blur-sm shadow-xl">
              <CatIcon className="h-8 w-8 text-white" />
            </div>
            <div>
              <p className="text-white/60 text-sm font-medium uppercase tracking-widest mb-1">{t("explore.eyebrow")}</p>
              <h1 className="text-3xl font-heading font-black text-white">{catLabel}</h1>
              <p className="text-white/70 text-sm mt-1">{t("explore.hero_subtitle")}</p>
            </div>
          </div>
        </div>
      </div>

      <div className="container mx-auto py-8 px-4 max-w-6xl">
        {/* ─── Category Tabs ─── */}
        <div className="flex gap-2 flex-wrap mb-7">
          {Object.entries(CATEGORY_MAP).filter(([key]) => key !== "service").map(([key, c]) => {
            const Icon = c.icon
            const active = typeParam === key
            return (
              <Link key={key} href={`/explore?type=${key}`}>
                <button className={`inline-flex items-center gap-2 px-4 py-2 rounded-full text-sm font-semibold border transition-all duration-200 ${
                  active
                    ? `bg-gradient-to-r ${c.gradient} text-white border-transparent shadow-lg`
                    : "glass border-white/10 text-muted-foreground hover:text-foreground hover:border-white/20"
                }`}>
                  <Icon className="h-3.5 w-3.5" />
                  {t(`nav.${c.navKey}`)}
                </button>
              </Link>
            )
          })}
        </div>

        {/* ─── Search Bar ─── */}
        {typeParam !== "favorites" && (
          <div className="space-y-4 mb-8">
            <div className="flex gap-2 glass border border-white/10 rounded-2xl p-3 shadow-xl">
              <div className="relative flex-1">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                <Input
                  className="pl-9 border-0 shadow-none focus-visible:ring-0 bg-transparent text-base placeholder:text-muted-foreground"
                  value={searchQuery}
                  onChange={e => setSearchQuery(e.target.value)}
                  placeholder={t("explore.search_placeholder")}
                  onKeyDown={e => e.key === "Enter" && doSearch(searchQuery, city, cat.venueTypes)}
                />
              </div>
              <div className="w-px bg-white/10 self-stretch my-1" />
              <div className="relative flex items-center">
                <MapPin className="absolute left-3 h-4 w-4 text-muted-foreground pointer-events-none" />
                <select
                  value={city}
                  onChange={e => { setCity(e.target.value); doSearch(searchQuery, e.target.value, cat.venueTypes) }}
                  className="appearance-none pl-9 pr-8 py-2 text-sm font-medium bg-transparent border-0 outline-none cursor-pointer text-foreground"
                >
                  {CITIES.map(c => <option key={c} className="bg-background">{c}</option>)}
                </select>
              </div>
              <Button onClick={() => doSearch(searchQuery, city, cat.venueTypes)} className="gap-1.5 rounded-xl px-5">
                <Search className="h-4 w-4" /> {t("explore.search_button")}
              </Button>
            </div>

            {/* ─── Category-specific Amenity Filter Pills (No Emoji & i18n Supported) ─── */}
            {(CATEGORY_AMENITIES[typeParam] || []).length > 0 && (
              <div className="flex items-center gap-2 flex-wrap pt-1">
                <span className="text-xs font-semibold text-muted-foreground flex items-center gap-1 mr-1">
                  <SlidersHorizontal className="h-3.5 w-3.5" /> {t("explore.filter_amenities")}
                </span>
                {(CATEGORY_AMENITIES[typeParam] || []).map((amenId) => {
                  const active = selectedAmenities.includes(amenId)
                  return (
                    <button
                      key={amenId}
                      onClick={() => toggleAmenity(amenId)}
                      className={`inline-flex items-center px-3 py-1.5 rounded-full text-xs font-medium border transition-all duration-200 ${
                        active
                          ? "bg-primary text-primary-foreground border-primary shadow-md shadow-primary/20 scale-105"
                          : "glass border-white/10 text-muted-foreground hover:text-foreground hover:border-white/20"
                      }`}
                    >
                      {t(`explore.amenities.${amenId}`, amenId)}
                    </button>
                  )
                })}
                {selectedAmenities.length > 0 && (
                  <button
                    onClick={() => {
                      setSelectedAmenities([])
                      doSearch(searchQuery, city, cat.venueTypes, [])
                    }}
                    className="text-xs text-rose-400 hover:text-rose-300 font-medium ml-1 underline underline-offset-2"
                  >
                    {t("explore.clear_filter", { count: selectedAmenities.length })}
                  </button>
                )}
              </div>
            )}
          </div>
        )}

        {/* ─── Results ─── */}
        {loading ? (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 6 }).map((_, i) => <SkeletonCard key={i} />)}
          </div>
        ) : venues.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-24 text-center">
            <div className={`h-24 w-24 rounded-3xl bg-gradient-to-br ${cat.gradient} flex items-center justify-center mb-6 opacity-20`}>
              <CatIcon className="h-12 w-12 text-white" />
            </div>
            <p className="font-bold text-xl mb-2">{t("explore.empty_title")}</p>
            <p className="text-sm text-muted-foreground">{t("explore.empty_desc")}</p>
            {debugError && (
              <p className="mt-4 text-xs text-red-400 bg-red-500/10 border border-red-500/20 rounded-lg px-4 py-2 max-w-md break-all">
                Debug: {debugError}
              </p>
            )}
          </div>
        ) : (
          <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {venues.map((venue: any) => {
              const vid = String(venue.id)
              const isFav = favorites.has(vid)
              const displayName = getVenueName(venue, i18n.language)
              return (
                <div key={vid} className="glass border border-white/10 rounded-2xl overflow-hidden hover:shadow-2xl hover:shadow-primary/10 hover:-translate-y-1 transition-all duration-300 group flex flex-col justify-between">
                  <div>
                    {/* Image */}
                    <div className={`h-52 bg-gradient-to-br ${cat.cardBg} relative overflow-hidden`}>
                      {venue.image_urls?.[0] ? (
                        <img src={venue.image_urls[0]} alt={displayName} className="w-full h-full object-cover group-hover:scale-105 transition-transform duration-500" />
                      ) : (
                        <div className="w-full h-full flex items-center justify-center">
                          <CatIcon className={`h-12 w-12 opacity-20 ${cat.textColor}`} />
                        </div>
                      )}
                      {/* Favorite button */}
                      <button
                        onClick={() => toggleFavorite(vid)}
                        className="absolute top-3 right-3 h-10 w-10 rounded-full glass backdrop-blur-md border border-white/20 flex items-center justify-center shadow-lg hover:scale-110 transition-transform"
                      >
                        <Heart className={`h-4 w-4 transition-colors ${isFav ? "fill-red-500 text-red-500" : "text-white/70"}`} />
                      </button>
                      {/* Rating badge */}
                      {venue.avg_rating && (
                        <div className="absolute bottom-3 left-3 flex items-center gap-1 glass backdrop-blur-md border border-white/20 rounded-full px-2.5 py-1">
                          <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" />
                          <span className="text-xs font-bold text-white">{venue.avg_rating.toFixed(1)}</span>
                        </div>
                      )}
                      {/* Category badge */}
                      <div className={`absolute top-3 left-3 flex items-center gap-1 bg-gradient-to-r ${cat.gradient} rounded-full px-2.5 py-1 opacity-90`}>
                        <CatIcon className="h-3 w-3 text-white" />
                        <span className="text-[10px] font-bold text-white uppercase">{catLabel}</span>
                      </div>
                    </div>

                    {/* Info */}
                    <div className="p-4 pb-2">
                      <Link href={`/venue/${vid}`} className="font-heading font-bold text-base group-hover:text-primary transition-colors line-clamp-1 mb-1 block">
                        {displayName}
                      </Link>

                      <p className="text-sm text-muted-foreground flex items-center gap-1.5 mb-2">
                        <MapPin className="h-3.5 w-3.5 flex-shrink-0" />
                        {venue.district ? `${venue.district}, ${venue.city}` : venue.city}
                      </p>

                      {/* Amenities Badges */}
                      {venue.amenities && venue.amenities.length > 0 && (
                        <div className="flex flex-wrap gap-1 my-2.5">
                          {venue.amenities.slice(0, 3).map((amenItem: string, aIdx: number) => (
                            <span key={aIdx} className="text-[10px] font-medium px-2 py-0.5 rounded-md bg-white/5 border border-white/10 text-muted-foreground">
                              {t(`explore.amenities.${amenItem}`, amenItem)}
                            </span>
                          ))}
                          {venue.amenities.length > 3 && (
                            <span className="text-[10px] font-medium px-1.5 py-0.5 rounded-md bg-white/5 text-muted-foreground/60">
                              +{venue.amenities.length - 3}
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="p-4 pt-0">
                    <div className="flex items-center justify-between border-t border-white/5 pt-3">
                      <div>
                        {venue.price_per_person ? (
                          <p className="text-sm font-bold">
                            ~{venue.price_per_person.toLocaleString()}
                            <span className="text-xs font-normal text-muted-foreground">{t("explore.price_per_person_suffix")}</span>
                          </p>
                        ) : (
                          <p className="text-xs text-muted-foreground">{t("explore.contact_price")}</p>
                        )}
                        {venue.capacity_max && (
                          <p className="text-xs text-muted-foreground flex items-center gap-1 mt-0.5">
                            <Users className="h-3 w-3" /> {t("explore.max_people", { count: venue.capacity_max })}
                          </p>
                        )}
                      </div>
                      <Button asChild size="sm" variant="outline" className="rounded-xl text-sm border-white/10 hover:bg-white/10">
                        <Link href={`/venue/${vid}`}>{t("explore.view_details")}</Link>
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
    <div className="relative min-h-screen">
      <AnimatedBackground />
      <div className="relative z-10">
        <Suspense fallback={
          <div>
            <div className="h-[120px] bg-gradient-to-br from-blue-500 to-indigo-600 animate-pulse relative overflow-hidden">
              <div className="absolute inset-0 bg-black/20" />
            </div>
            <div className="container mx-auto py-8 px-4 max-w-6xl">
              <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
                {Array.from({ length: 6 }).map((_, i) => <SkeletonCard key={i} />)}
              </div>
            </div>
          </div>
        }>
          <ExploreContent />
        </Suspense>
      </div>
    </div>
  )
}
