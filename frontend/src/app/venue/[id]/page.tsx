"use client"

import { useEffect, useState } from "react"
import { useParams } from "next/navigation"
import { getVenue } from "@/lib/api"
import { MapPin, Star, Phone, Globe, Info, Loader2, CheckCircle2, Mail } from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { useTranslation } from "react-i18next"
import { getVenueName } from "@/lib/utils"

export default function VenueDashboardPage() {
  const { i18n } = useTranslation()
  const { id } = useParams()
  const [venue, setVenue] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [lightboxOpen, setLightboxOpen] = useState(false)
  const [lightboxIndex, setLightboxIndex] = useState(0)

  useEffect(() => {
    if (!id) return;

    // Check if ID is a valid UUID
    const uuidRegex = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
    if (!uuidRegex.test(id as string)) {
      console.warn("Invalid UUID format for venue:", id);
      setVenue(null);
      setLoadError("not_found");
      setLoading(false);
      return;
    }

    getVenue(id as string)
      .then(data => setVenue(data))
      .catch(err => {
        console.error(err)
        setLoadError(err?.status === 404 ? "not_found" : "error")
      })
      .finally(() => setLoading(false))
  }, [id])

  if (loading) {
    return (
      <div className="flex h-screen items-center justify-center">
        <Loader2 className="h-10 w-10 animate-spin text-primary" />
      </div>
    )
  }

  if (!venue) {
    return (
      <div className="text-center p-20 text-red-500 text-xl font-bold">
        {loadError === "error"
          ? "Đã có lỗi xảy ra khi tải địa điểm. Vui lòng thử lại sau."
          : "Không tìm thấy địa điểm!"}
      </div>
    )
  }

  const displayName = getVenueName(venue, i18n.language)

  // Fallback data if DB doesn't have it (since OSM data might be sparse)
  const images = venue.image_urls?.length > 0 ? venue.image_urls : [
    "https://images.unsplash.com/photo-1542314831-c6a4d27ce66b?auto=format&fit=crop&w=1200&q=80",
    "https://images.unsplash.com/photo-1571003123894-1f0594d2b5d9?auto=format&fit=crop&w=600&q=80",
    "https://images.unsplash.com/photo-1566073771259-6a8506099945?auto=format&fit=crop&w=600&q=80",
  ]

  const amenities = venue.amenities?.length > 0 ? venue.amenities : [
    "Wifi miễn phí", "Hồ bơi ngoài trời", "Nhà hàng", "Phòng họp", "Bãi đậu xe", "Dịch vụ Spa"
  ]

  const contactPhone = venue.data_sources?.phone || venue.data_sources?.osm?.tags?.phone || "090 123 4567 (Demo)"
  const website = venue.data_sources?.website || venue.data_sources?.osm?.tags?.website || "https://bonding.com"
  const email = venue.data_sources?.email || venue.data_sources?.osm?.tags?.email || ""

  return (
    <>
      <div className="min-h-screen bg-slate-50 dark:bg-slate-900 pb-20">
        {/* Hero Banner */}
        <div className="relative h-[440px] w-full overflow-hidden cursor-pointer group pt-0" onClick={() => { setLightboxIndex(0); setLightboxOpen(true); }}>
          <img src={images[0]} alt={displayName} className="object-cover w-full h-full group-hover:scale-105 transition-transform duration-500" />
          <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/20 to-transparent" />
          <div className="absolute bottom-0 left-0 right-0 container mx-auto px-4 pb-8">
            <div className="flex items-center gap-2 mb-2">
              <Badge variant="secondary" className="bg-primary/20 text-white hover:bg-primary/30 border-none">
                {venue.venue_types?.[0] || "Resort & Hotel"}
              </Badge>
              <div className="flex items-center text-yellow-400">
                <Star className="w-4 h-4 fill-current" />
                <span className="ml-1 text-white font-medium">{venue.avg_rating || "4.8"}</span>
              </div>
            </div>
            <h1 className="text-4xl md:text-5xl font-bold text-white mb-2">{displayName}</h1>
            <div className="flex items-center text-gray-200">
              <MapPin className="w-5 h-5 mr-2" />
              <span>{venue.address}, {venue.city}</span>
            </div>
          </div>
        </div>

        <div className="container mx-auto px-4 mt-8 grid grid-cols-1 lg:grid-cols-3 gap-8">
          {/* Main Content */}
          <div className="lg:col-span-2 space-y-8">

            <Card>
              <CardHeader>
                <CardTitle className="text-2xl flex items-center gap-2"><Info className="text-primary" /> Tổng quan</CardTitle>
              </CardHeader>
              <CardContent className="text-slate-600 dark:text-slate-300 leading-relaxed">
                {displayName} là một trong những lựa chọn tuyệt vời tại {venue.city}. Với sức chứa lý tưởng từ {venue.capacity_min} đến {venue.capacity_max} khách, nơi đây phù hợp cho các hoạt động {venue.suitable_activities?.join(", ") || "Teambuilding, Hội nghị, Nghỉ dưỡng"}.
                Không gian rộng rãi, thoáng mát cùng nhiều tiện ích đi kèm sẽ mang lại trải nghiệm đáng nhớ cho chuyến đi của bạn
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-2xl flex items-center gap-2"><CheckCircle2 className="text-primary" /> Tiện ích nổi bật</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
                  {amenities.map((item: string, idx: number) => (
                    <div key={idx} className="flex items-center gap-2 text-slate-700 dark:text-slate-200">
                      <div className="h-2 w-2 bg-green-500 rounded-full" />
                      <span>{item}</span>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>

            {/* Reviews Card */}
            {venue.data_sources?.user_reviews && venue.data_sources.user_reviews.length > 0 && (
              <Card>
                <CardHeader>
                  <CardTitle className="text-2xl flex items-center gap-2">
                    <Star className="text-amber-500 fill-amber-500 w-6 h-6" /> Đánh giá từ khách hàng ({venue.data_sources.user_reviews.length})
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-6">
                  {/* Summary row */}
                  <div className="flex items-center gap-6 bg-slate-100/50 dark:bg-white/5 rounded-2xl p-5 border border-slate-200/50 dark:border-white/5">
                    <div className="text-center border-r border-slate-200 dark:border-white/10 pr-6">
                      <div className="text-4xl font-bold text-slate-800 dark:text-slate-100">{venue.avg_rating ? venue.avg_rating.toFixed(1) : "4.8"}</div>
                      <div className="text-xs text-slate-500 mt-1">trên 5 điểm</div>
                    </div>
                    <div className="flex flex-col justify-center">
                      <div className="flex items-center text-amber-500 gap-0.5">
                        {Array.from({ length: 5 }).map((_, idx) => {
                          const starRating = Math.round(venue.avg_rating || 4.8);
                          return (
                            <Star
                              key={idx}
                              className={`w-5 h-5 ${idx < starRating ? "fill-amber-500 text-amber-500" : "text-slate-300 dark:text-slate-600"
                                }`}
                            />
                          );
                        })}
                      </div>
                      <div className="text-sm text-slate-600 dark:text-slate-300 mt-1.5 font-medium">
                        Dựa trên nhận xét thực tế từ khách du lịch & người dùng
                      </div>
                    </div>
                  </div>

                  {/* Reviews List */}
                  <div className="divide-y divide-slate-100 dark:divide-white/5 space-y-4">
                    {venue.data_sources.user_reviews.map((rev: any, idx: number) => (
                      <div key={idx} className={`${idx > 0 ? "pt-4" : ""}`}>
                        <div className="flex items-center justify-between gap-2 mb-1.5">
                          <span className="font-bold text-slate-800 dark:text-slate-200 text-base">{rev.Name || rev.name || "Khách ẩn danh"}</span>
                          <div className="flex items-center text-amber-500 gap-0.5">
                            {Array.from({ length: 5 }).map((_, sIdx) => {
                              const ratingVal = Number(rev.Rating || rev.rating || 5);
                              return (
                                <Star
                                  key={sIdx}
                                  className={`w-3.5 h-3.5 ${sIdx < ratingVal ? "fill-amber-500 text-amber-500" : "text-slate-300 dark:text-slate-600"
                                    }`}
                                />
                              );
                            })}
                          </div>
                        </div>
                        <p className="text-slate-600 dark:text-slate-300 text-sm leading-relaxed whitespace-pre-line">
                          {rev.Description || rev.description || "Không có nhận xét chi tiết."}
                        </p>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
            )}

            {/* Gallery */}
            <div className="grid grid-cols-2 gap-4">
              {images.slice(1).map((img: string, idx: number) => (
                <img
                  key={idx}
                  src={img}
                  alt="Gallery"
                  className="rounded-xl object-cover h-[250px] w-full shadow-sm hover:opacity-90 transition-opacity cursor-pointer"
                  onClick={() => { setLightboxIndex(idx + 1); setLightboxOpen(true); }}
                />
              ))}
            </div>
          </div>

          {/* Sidebar Info */}
          <div className="space-y-6">
            <Card className="border-t-4 border-t-primary">
              <CardHeader>
                <CardTitle className="text-xl">Thông tin liên hệ</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <div className="flex items-center gap-3">
                  <div className="bg-primary/10 p-3 rounded-full text-primary">
                    <Phone className="w-5 h-5" />
                  </div>
                  <div>
                    <p className="text-sm text-gray-500">Số điện thoại</p>
                    <p className="font-medium">{contactPhone}</p>
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <div className="bg-primary/10 p-3 rounded-full text-primary">
                    <Globe className="w-5 h-5" />
                  </div>
                  <div>
                    <p className="text-sm text-gray-500">Website / Mạng xã hội</p>
                    <a href={website} target="_blank" rel="noreferrer" className="font-medium text-primary hover:underline truncate w-48 block">
                      {website}
                    </a>
                  </div>
                </div>
                {email && (
                  <div className="flex items-center gap-3">
                    <div className="bg-primary/10 p-3 rounded-full text-primary">
                      <Mail className="w-5 h-5" />
                    </div>
                    <div>
                      <p className="text-sm text-gray-500">Email</p>
                      <a href={`mailto:${email}`} className="font-medium text-primary hover:underline truncate w-48 block">
                        {email}
                      </a>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle className="text-xl">Ngân sách dự kiến</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="text-3xl font-bold text-primary mb-2">
                  {venue.price_per_person ? `${venue.price_per_person.toLocaleString()} ₫` : "500,000 ₫"}
                  <span className="text-sm text-gray-500 font-normal"> / người</span>
                </div>
                <p className="text-sm text-slate-500">Giá có thể thay đổi tùy thuộc vào mùa du lịch</p>
              </CardContent>
            </Card>
          </div>
        </div>
      </div>

      {/* Lightbox Modal */}
      {lightboxOpen && (
        <div className="fixed inset-0 z-50 bg-black/95 flex flex-col items-center justify-center" onClick={() => setLightboxOpen(false)}>
          <button className="absolute top-4 right-4 text-white p-2 hover:bg-white/10 rounded-full transition-colors" onClick={() => setLightboxOpen(false)}>
            <svg xmlns="http://www.w3.org/2000/svg" width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M18 6 6 18" /><path d="m6 6 12 12" /></svg>
          </button>

          <div className="relative max-w-5xl max-h-[85vh] w-full px-12 flex items-center justify-center" onClick={(e) => e.stopPropagation()}>
            {images.length > 1 && (
              <button
                className="absolute left-2 text-white p-2 hover:bg-white/10 rounded-full transition-colors"
                onClick={(e) => { e.stopPropagation(); setLightboxIndex((prev) => (prev > 0 ? prev - 1 : images.length - 1)) }}
              >
                <svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="m15 18-6-6 6-6" /></svg>
              </button>
            )}

            <img src={images[lightboxIndex]} alt="Gallery Full" className="max-h-[85vh] max-w-full object-contain select-none" />

            {images.length > 1 && (
              <button
                className="absolute right-2 text-white p-2 hover:bg-white/10 rounded-full transition-colors"
                onClick={(e) => { e.stopPropagation(); setLightboxIndex((prev) => (prev < images.length - 1 ? prev + 1 : 0)) }}
              >
                <svg xmlns="http://www.w3.org/2000/svg" width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="m9 18 6-6-6-6" /></svg>
              </button>
            )}
          </div>

          <div className="text-white mt-6 font-medium bg-black/50 px-4 py-1.5 rounded-full text-sm">
            {lightboxIndex + 1} / {images.length}
          </div>
        </div>
      )}
    </>
  )
}
