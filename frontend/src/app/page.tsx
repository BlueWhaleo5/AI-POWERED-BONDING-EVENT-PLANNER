import Link from "next/link"
import { Button } from "@/components/ui/button"
import {
  Calendar, Users, MapPin, Sparkles, Heart,
  ArrowRight, CheckCircle, Star, Zap, Clock, Building2
} from "lucide-react"

export default function LandingPage() {
  return (
    <div className="flex flex-col min-h-screen overflow-hidden">
      <main className="flex-1">

        {/* ─── Hero ─────────────────────────────────────── */}
        <section className="relative w-full py-20 md:py-32 lg:py-40 overflow-hidden">
          {/* Background */}
          <div className="absolute inset-0 bg-[radial-gradient(ellipse_80%_60%_at_50%_-10%,_oklch(0.93_0.05_150),_white)] dark:bg-[radial-gradient(ellipse_80%_60%_at_50%_-10%,_oklch(0.2_0.05_150),_oklch(0.145_0_0))]" />
          {/* Decorative orbs */}
          <div className="absolute -top-32 -left-32 w-[600px] h-[600px] bg-green-200/30 rounded-full blur-3xl pointer-events-none dark:bg-green-700/15" />
          <div className="absolute -bottom-32 -right-32 w-[500px] h-[500px] bg-emerald-200/30 rounded-full blur-3xl pointer-events-none dark:bg-emerald-700/15" />

          <div className="relative container px-4 md:px-6 mx-auto">
            <div className="flex flex-col items-center gap-8 text-center max-w-4xl mx-auto">

              <div className="space-y-4">
                <h1 className="text-5xl font-extrabold tracking-tight sm:text-6xl md:text-7xl leading-[1.25]">
                  Nền tảng quản lý
                  <br />
                  <span className="animate-gradient-text bg-gradient-to-r from-slate-700 via-gray-900 to-slate-800 dark:from-slate-200 dark:via-white dark:to-slate-300 bg-clip-text text-transparent">
                    Sự kiện & Teambuilding B2B
                  </span>
                </h1>
                <p className="mx-auto max-w-[600px] text-gray-500 md:text-xl dark:text-gray-400 leading-relaxed">
                  Lên kế hoạch chi tiết, tự động hóa quản lý nhà cung cấp và mang đến trải nghiệm Event đỉnh cao với sức mạnh của BondAI.
                </p>
              </div>

              {/* CTAs */}
              <div className="flex flex-col sm:flex-row gap-3 w-full sm:w-auto">
                <Button asChild size="lg" className="h-12 px-8 font-semibold gap-2 text-base shadow-lg shadow-green-500/25 hover:shadow-xl hover:shadow-green-500/35 hover:-translate-y-0.5 transition-all">
                  <Link href="/register">
                    Bắt đầu miễn phí <ArrowRight className="h-4 w-4" />
                  </Link>
                </Button>
                <Button asChild size="lg" variant="outline" className="h-12 px-8 font-semibold text-base bg-white/80 dark:bg-white/5 backdrop-blur-sm hover:-translate-y-0.5 transition-transform">
                  <Link href="/login">Đăng nhập</Link>
                </Button>
              </div>

              {/* Trust badges */}
              <div className="flex flex-wrap items-center justify-center gap-6 text-sm text-gray-500 font-medium">
                {["Dành cho Doanh nghiệp", "Quản lý Vendor thông minh", "Trợ lý AI 24/7"].map((text) => (
                  <div key={text} className="flex items-center gap-1.5">
                    <CheckCircle className="h-4 w-4 text-emerald-600 flex-shrink-0" />
                    <span>{text}</span>
                  </div>
                ))}
              </div>

              {/* App mockup */}
              <div className="animate-float mt-4 relative w-full max-w-2xl">
                <div className="rounded-2xl border border-gray-200/80 dark:border-gray-700/50 shadow-2xl shadow-blue-500/10 bg-white dark:bg-slate-900 overflow-hidden">
                  {/* Browser chrome */}
                  <div className="flex items-center gap-1.5 px-4 py-3 border-b border-gray-100 dark:border-gray-800 bg-gray-50 dark:bg-slate-800/60">
                    <div className="h-2.5 w-2.5 rounded-full bg-red-400" />
                    <div className="h-2.5 w-2.5 rounded-full bg-yellow-400" />
                    <div className="h-2.5 w-2.5 rounded-full bg-green-400" />
                    <div className="flex-1 mx-4 h-5 rounded bg-white dark:bg-slate-700 border border-gray-200 dark:border-slate-600 flex items-center px-2.5">
                      <span className="text-xs text-gray-400 truncate">bonding.vn/draft</span>
                    </div>
                  </div>
                  {/* Content skeleton */}
                  <div className="p-5 space-y-4">
                    <div className="flex items-center justify-between">
                      <div className="space-y-2">
                        <div className="h-4 w-52 bg-gray-200 dark:bg-slate-700 rounded-full" />
                        <div className="h-3 w-32 bg-gray-100 dark:bg-slate-800 rounded-full" />
                      </div>
                      <div className="h-8 w-28 bg-primary/15 rounded-lg" />
                    </div>
                    {/* Tab pills */}
                    <div className="flex gap-2">
                      {["Địa điểm", "Timeline", "Ngân sách", "Checklist"].map((tab, i) => (
                        <div key={tab} className={`px-3 py-1 rounded-full text-xs font-medium ${i === 0 ? "bg-primary text-white" : "bg-gray-100 dark:bg-slate-800 text-gray-400"}`}>
                          {tab}
                        </div>
                      ))}
                    </div>
                    {/* Venue cards skeleton */}
                    <div className="grid grid-cols-3 gap-3">
                      {[
                        { color: "from-green-100 to-emerald-100 dark:from-green-900/30 dark:to-emerald-900/30" },
                        { color: "from-teal-100 to-cyan-100 dark:from-teal-900/30 dark:to-cyan-900/30" },
                        { color: "from-emerald-100 to-green-100 dark:from-emerald-900/30 dark:to-green-900/30" },
                      ].map(({ color }, i) => (
                        <div key={i} className="rounded-xl border border-gray-100 dark:border-slate-700 p-3 space-y-2">
                          <div className={`h-20 bg-gradient-to-br ${color} rounded-lg flex items-center justify-center`}>
                            <MapPin className="h-6 w-6 text-primary/30" />
                          </div>
                          <div className="h-2.5 w-3/4 bg-gray-200 dark:bg-slate-700 rounded-full" />
                          <div className="h-2 w-1/2 bg-gray-100 dark:bg-slate-800 rounded-full" />
                          <div className="h-6 w-full bg-primary/10 rounded-lg" />
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
                {/* Fade out bottom */}
                <div className="absolute bottom-0 left-0 right-0 h-20 bg-gradient-to-t from-white dark:from-slate-950 to-transparent pointer-events-none" />
              </div>
            </div>
          </div>
        </section>

        {/* ─── Stats bar ────────────────────────────────── */}
        <section className="py-14 border-y border-gray-100 dark:border-gray-800 bg-white dark:bg-slate-950">
          <div className="container mx-auto px-4">
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-8 text-center">
              {[
                { value: "500+", label: "Sự kiện thành công", icon: Building2 },
                { value: "Tự động", label: "Quản lý Vendor & RSVPs", icon: Clock },
                { value: "50+", label: "Đối tác cung cấp dịch vụ", icon: MapPin },
                { value: "4.9/5", label: "Đánh giá hài lòng", icon: Star },
              ].map(({ value, label, icon: Icon }) => (
                <div key={label} className="flex flex-col items-center gap-1.5">
                  <Icon className="h-5 w-5 text-slate-400 mb-1" />
                  <div className="text-3xl font-extrabold bg-gradient-to-r from-slate-700 to-slate-900 dark:from-white dark:to-slate-300 bg-clip-text text-transparent">
                    {value}
                  </div>
                  <div className="text-sm text-gray-500 font-medium">{label}</div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ─── How it works ─────────────────────────────── */}
        <section className="w-full py-20 bg-slate-50 dark:bg-slate-900/40">
          <div className="container px-4 md:px-6 mx-auto">
            <div className="text-center mb-14">
              <div className="inline-flex items-center gap-2 text-slate-600 dark:text-slate-400 text-sm font-semibold mb-3 uppercase tracking-wider">
                Quy trình tối ưu
              </div>
              <h2 className="text-3xl md:text-4xl font-bold mb-3 tracking-tight">Tổ chức sự kiện chuyên nghiệp với BondAI</h2>
              <p className="text-gray-500 max-w-md mx-auto">Kiểm soát mọi thứ từ ngân sách đến vendors chỉ trong một nền tảng</p>
            </div>

            <div className="grid md:grid-cols-3 gap-10 max-w-4xl mx-auto relative">
              {/* Connector lines (desktop only) */}
              <div className="hidden md:block absolute top-10 left-[calc(33.3%+1rem)] right-[calc(33.3%+1rem)] h-px bg-gradient-to-r from-green-200 to-emerald-200 dark:from-green-700 dark:to-emerald-700" />

              {[
                {
                  num: "1",
                  icon: Users,
                  title: "Khởi tạo Yêu cầu",
                  desc: "Xác định quy mô, ngân sách và loại hình sự kiện (Hội thảo, Teambuilding, Gala).",
                  iconBg: "bg-slate-100 dark:bg-slate-800",
                  iconColor: "text-slate-700 dark:text-slate-300",
                  numBg: "bg-slate-800",
                },
                {
                  num: "2",
                  icon: Sparkles,
                  title: "Copilot Phân bổ",
                  desc: "AI tự động thiết kế timeline, dự toán chi phí và tìm kiếm vendors phù hợp.",
                  iconBg: "bg-emerald-50 dark:bg-emerald-900/20",
                  iconColor: "text-emerald-600 dark:text-emerald-400",
                  numBg: "bg-emerald-600",
                },
                {
                  num: "3",
                  icon: Heart,
                  title: "Quản lý & Thu thập RSVP",
                  desc: "Theo dõi số lượng tham dự, chuyến bay, phòng khách sạn hoàn toàn tự động.",
                  iconBg: "bg-slate-100 dark:bg-slate-800",
                  iconColor: "text-slate-700 dark:text-slate-300",
                  numBg: "bg-slate-800",
                },
              ].map(({ num, icon: Icon, title, desc, iconBg, iconColor, numBg }) => (
                <div key={num} className="flex flex-col items-center text-center group">
                  <div className={`relative h-20 w-20 rounded-2xl ${iconBg} flex items-center justify-center mb-5 group-hover:scale-105 transition-transform shadow-sm`}>
                    <Icon className={`h-9 w-9 ${iconColor}`} />
                    <span className={`absolute -top-2 -right-2 h-6 w-6 rounded-full ${numBg} text-white text-xs font-black flex items-center justify-center shadow`}>
                      {num}
                    </span>
                  </div>
                  <h3 className="text-lg font-bold mb-2">{title}</h3>
                  <p className="text-sm text-gray-500 dark:text-gray-400 leading-relaxed">{desc}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ─── Features ─────────────────────────────────── */}
        <section id="features" className="w-full py-20 bg-white dark:bg-slate-950">
          <div className="container px-4 md:px-6 mx-auto">
            <div className="text-center mb-14">
              <div className="inline-flex items-center gap-2 text-primary text-sm font-semibold mb-3">
                Tính năng
              </div>
              <h2 className="text-3xl md:text-4xl font-bold mb-3">Tất cả những gì bạn cần</h2>
              <p className="text-gray-500 max-w-lg mx-auto">Từ lên kế hoạch đến bình chọn, xếp phòng, xếp xe - Bonding lo hết</p>
            </div>

            <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
              {[
                {
                  icon: MapPin,
                  title: "Địa điểm chuẩn xác",
                  desc: "Bonding tìm kiếm địa điểm phù hợp nhất với quy mô và ngân sách của bạn.",
                  gradient: "from-blue-500 to-cyan-500",
                  cardBg: "from-blue-50 to-cyan-50 dark:from-blue-950/40 dark:to-cyan-950/40",
                  border: "border-blue-100/60 dark:border-blue-800/30",
                },
                {
                  icon: Calendar,
                  title: "Lịch trình chi tiết",
                  desc: "Timeline rõ ràng từng giờ với chi phí ước tính, có thể tùy chỉnh thoải mái.",
                  gradient: "from-violet-500 to-purple-500",
                  cardBg: "from-violet-50 to-purple-50 dark:from-violet-950/40 dark:to-purple-950/40",
                  border: "border-violet-100/60 dark:border-violet-800/30",
                },
                {
                  icon: Users,
                  title: "Bình chọn nhóm",
                  desc: "Chia sẻ link để cả nhóm bình chọn địa điểm, ngày đi và thu thập RSVP.",
                  gradient: "from-rose-500 to-pink-500",
                  cardBg: "from-rose-50 to-pink-50 dark:from-rose-950/40 dark:to-pink-950/40",
                  border: "border-rose-100/60 dark:border-rose-800/30",
                },
                {
                  icon: Heart,
                  title: "Lưu yêu thích",
                  desc: "Lưu các địa điểm yêu thích để dùng nhanh khi lên kế hoạch lần sau.",
                  gradient: "from-amber-500 to-orange-500",
                  cardBg: "from-amber-50 to-orange-50 dark:from-amber-950/40 dark:to-orange-950/40",
                  border: "border-amber-100/60 dark:border-amber-800/30",
                },
              ].map(({ icon: Icon, title, desc, gradient, cardBg, border }) => (
                <div
                  key={title}
                  className={`flex flex-col gap-4 p-6 rounded-2xl bg-gradient-to-br ${cardBg} border ${border} hover:shadow-lg hover:-translate-y-1 transition-all duration-200 cursor-default`}
                >
                  <div className={`flex h-12 w-12 items-center justify-center rounded-xl bg-gradient-to-br ${gradient} shadow-md`}>
                    <Icon className="h-6 w-6 text-white" />
                  </div>
                  <div>
                    <h3 className="text-base font-bold mb-1.5">{title}</h3>
                    <p className="text-sm text-gray-500 dark:text-gray-400 leading-relaxed">{desc}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ─── CTA Banner ───────────────────────────────── */}
        <section className="relative w-full py-24 overflow-hidden">
          <div className="absolute inset-0 bg-gradient-to-br from-green-600 via-emerald-600 to-teal-700" />
          {/* Decorative shapes */}
          <div className="absolute -top-16 -right-16 w-72 h-72 rounded-full bg-white/5" />
          <div className="absolute -bottom-10 -left-10 w-52 h-52 rounded-full bg-white/5" />
          <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[800px] h-[800px] rounded-full bg-white/[0.02]" />

          <div className="relative container px-4 mx-auto text-center text-white max-w-2xl">
            <div className="inline-flex items-center gap-2 bg-white/20 backdrop-blur-sm rounded-full px-4 py-1.5 text-sm font-medium mb-6">
              Bắt đầu ngay hôm nay
            </div>
            <h2 className="text-3xl md:text-4xl font-bold mb-4">Sẵn sàng lên kế hoạch chưa?</h2>
            <p className="text-white/70 mb-8 text-lg max-w-sm mx-auto">
              Đăng ký miễn phí - không cần thẻ tín dụng, không ràng buộc.
            </p>
            <Button asChild size="lg" className="bg-white text-blue-700 hover:bg-blue-50 font-bold px-10 h-12 text-base shadow-xl hover:shadow-2xl hover:-translate-y-0.5 transition-all">
              <Link href="/register">
                Tạo tài khoản miễn phí <ArrowRight className="h-4 w-4 ml-1" />
              </Link>
            </Button>
          </div>
        </section>

      </main>
    </div>
  )
}
