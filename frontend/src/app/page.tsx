import Link from "next/link"
import { Button } from "@/components/ui/button"
import {
  Calendar, Users, MapPin, Sparkles, Heart,
  ArrowRight, CheckCircle, Star, Zap, Clock, Building2, Crown
} from "lucide-react"
import { AnimatedBackground } from "@/components/ui/animated-background"
import { GlassCard } from "@/components/ui/glass-card"

export default function LandingPage() {
  return (
    <div className="flex flex-col min-h-screen overflow-hidden relative">
      <AnimatedBackground />

      <main className="flex-1 z-10 pt-16">
        {/* ─── Hero ─────────────────────────────────────── */}
        <section className="relative w-full py-20 md:py-32 lg:py-40">
          <div className="container px-4 md:px-6 mx-auto">
            <div className="flex flex-col items-center gap-10 text-center max-w-5xl mx-auto">

              {/* Headline */}
              <div className="space-y-7">
                <h1 className="text-6xl md:text-8xl lg:text-7xl font-heading font-black tracking-tighter leading-[1.2]">
                  Thiết kế <br />
                  <span className="text-transparent bg-clip-text bg-gradient-to-r from-primary via-secondary to-primary animate-gradient-text inline-block pb-2 pr-2">
                    Trải Nghiệm Hoàn Hảo
                  </span>
                </h1>
                <p className="mx-auto max-w-2xl text-muted-foreground md:text-xl leading-relaxed">
                  Lên kế hoạch chi tiết, tự động hóa quản lý nhà cung cấp và mang đến trải nghiệm teambuilding đỉnh cao nhờ trí tuệ nhân tạo.
                </p>
              </div>

              {/* CTAs */}
              <div className="flex flex-col sm:flex-row gap-4 w-full sm:w-auto">
                <Button asChild size="lg" className="h-14 px-10 rounded-full font-bold gap-2 text-lg bg-foreground text-background hover:bg-foreground/90 hover:-translate-y-1 hover:shadow-2xl hover:shadow-primary/30 transition-all duration-300">
                  <Link href="/register">
                    Bắt đầu miễn phí <ArrowRight className="h-5 w-5" />
                  </Link>
                </Button>
                <Button asChild size="lg" variant="outline" className="h-14 px-10 rounded-full font-bold text-lg glass border-border hover:-translate-y-1 transition-all duration-300">
                  <Link href="/login">Đăng nhập</Link>
                </Button>
              </div>

              {/* Trust badges */}
              <div className="flex flex-wrap items-center justify-center gap-8 text-sm text-muted-foreground font-medium mt-4">
                {["Dành cho Doanh nghiệp", "Quản lý Vendor thông minh", "Trợ lý AI 24/7"].map((text) => (
                  <div key={text} className="flex items-center gap-2">
                    <CheckCircle className="h-5 w-5 text-primary" />
                    <span>{text}</span>
                  </div>
                ))}
              </div>

              {/* Hero Mockup */}
              <div className="w-full max-w-4xl mt-12 relative animate-float-reverse">
                <div className="absolute inset-0 bg-gradient-to-t from-background via-transparent to-transparent z-10 pointer-events-none" />
                <GlassCard className="p-2 border-white/10 shadow-2xl">
                  <div className="rounded-2xl overflow-hidden border border-white/5 bg-background/50">
                    <div className="flex items-center gap-1.5 px-4 py-3 border-b border-white/5 bg-black/10">
                      <div className="h-3 w-3 rounded-full bg-red-500/80" />
                      <div className="h-3 w-3 rounded-full bg-yellow-500/80" />
                      <div className="h-3 w-3 rounded-full bg-green-500/80" />
                      <div className="ml-4 h-6 w-64 rounded-full bg-white/5 flex items-center px-3">
                        <span className="text-[10px] text-muted-foreground">bonding.vn/ai-planner</span>
                      </div>
                    </div>
                    {/* Mockup content */}
                    <div className="p-6 md:p-10 space-y-6">
                      <div className="flex justify-between items-start">
                        <div className="space-y-3">
                          <div className="h-8 w-64 bg-primary/20 rounded-lg" />
                          <div className="h-4 w-40 bg-muted rounded-full" />
                        </div>
                        <div className="h-10 w-32 rounded-full bg-secondary/20" />
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                        {[1, 2, 3].map(i => (
                          <div key={i} className="h-32 rounded-xl bg-white/5 border border-white/5 p-4 space-y-3">
                            <div className="h-10 w-10 rounded-full bg-primary/20" />
                            <div className="h-3 w-full bg-muted rounded-full" />
                            <div className="h-3 w-2/3 bg-muted rounded-full" />
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                </GlassCard>
              </div>
            </div>
          </div>
        </section>

        {/* ─── Stats bar ────────────────────────────────── */}
        <section className="py-10 border-y border-white/5 bg-background/40 backdrop-blur-md">
          <div className="container mx-auto px-4">
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-8 text-center">
              {[
                { value: "500+", label: "Sự kiện thành công", icon: Building2 },
                { value: "100%", label: "Tự động hóa", icon: Zap },
                { value: "50+", label: "Đối tác cao cấp", icon: Crown },
                { value: "4.9/5", label: "Hài lòng", icon: Star },
              ].map(({ value, label, icon: Icon }) => (
                <div key={label} className="flex flex-col items-center gap-2 group">
                  <div className="p-3 rounded-2xl bg-white/5 text-primary group-hover:scale-110 group-hover:bg-primary/20 transition-all duration-300">
                    <Icon className="h-6 w-6" />
                  </div>
                  <div className="text-4xl font-heading font-black text-foreground">
                    {value}
                  </div>
                  <div className="text-sm text-muted-foreground font-medium uppercase tracking-wider">{label}</div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ─── Bento Features ─────────────────────────────── */}
        <section id="features" className="w-full py-32">
          <div className="container px-4 md:px-6 mx-auto">
            <div className="text-center mb-20">
              <h2 className="text-4xl md:text-6xl font-heading font-black mb-6 tracking-tight">Tính năng Đột phá</h2>
              <p className="text-xl text-muted-foreground max-w-2xl mx-auto">Sức mạnh của trí tuệ nhân tạo kết hợp với thiết kế UI tối giản, giúp bạn quản lý mọi thứ trong nháy mắt.</p>
            </div>

            {/* Bento Grid */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-6 max-w-6xl mx-auto">

              {/* Feature 1 - Large */}
              <GlassCard hoverEffect className="md:col-span-2 md:row-span-2 group flex flex-col justify-between overflow-hidden">
                <div className="absolute top-0 right-0 p-8 opacity-10 group-hover:opacity-20 transition-opacity">
                  <Sparkles className="w-48 h-48 text-primary" />
                </div>
                <div className="space-y-4 z-10 mb-10">
                  <div className="inline-flex items-center justify-center w-12 h-12 rounded-2xl bg-primary/20 text-primary mb-2">
                    <Sparkles className="h-6 w-6" />
                  </div>
                  <h3 className="text-3xl font-heading font-bold">AI Copilot Phân bổ</h3>
                  <p className="text-lg text-muted-foreground max-w-md">
                    Bonding tự động thiết kế timeline chi tiết, dự toán ngân sách chuẩn xác và gợi ý vendor hoàn hảo nhất cho concept sự kiện của bạn.
                  </p>
                </div>

                {/* Visual Fake Graph/UI */}
                <div className="mt-auto bg-black/20 rounded-2xl p-4 border border-white/5 space-y-3 z-10 group-hover:-translate-y-2 transition-transform duration-500">
                  <div className="flex gap-2">
                    <div className="h-2 w-1/3 bg-primary rounded-full" />
                    <div className="h-2 w-1/4 bg-secondary rounded-full" />
                    <div className="h-2 w-1/2 bg-accent rounded-full" />
                  </div>
                  <div className="flex gap-2">
                    <div className="h-2 w-1/4 bg-primary rounded-full" />
                    <div className="h-2 w-1/2 bg-secondary rounded-full" />
                  </div>
                </div>
              </GlassCard>

              {/* Feature 2 - Small */}
              <GlassCard hoverEffect className="group">
                <div className="space-y-4">
                  <div className="inline-flex items-center justify-center w-12 h-12 rounded-2xl bg-secondary/20 text-secondary mb-2">
                    <Users className="h-6 w-6" />
                  </div>
                  <h3 className="text-2xl font-heading font-bold">Bình chọn nhóm</h3>
                  <p className="text-muted-foreground">
                    Gửi link khảo sát nhanh. AI tự động tổng hợp ý kiến, thống kê RSVP và chọn ngày tối ưu nhất cho cả công ty.
                  </p>
                </div>
              </GlassCard>

              {/* Feature 3 - Small */}
              <GlassCard hoverEffect className="group">
                <div className="space-y-4">
                  <div className="inline-flex items-center justify-center w-12 h-12 rounded-2xl bg-red-500/20 text-red-500 mb-2">
                    <MapPin className="h-6 w-6" />
                  </div>
                  <h3 className="text-2xl font-heading font-bold">Địa điểm chuẩn xác</h3>
                  <p className="text-muted-foreground">
                    Cơ sở dữ liệu hơn 1000+ địa điểm, nhà hàng, resort được cập nhật liên tục với giá cả minh bạch.
                  </p>
                </div>
              </GlassCard>

              {/* Feature 4 - Long */}
              <GlassCard hoverEffect className="md:col-span-3 flex flex-col md:flex-row items-center gap-8 p-8 group">
                <div className="flex-1 space-y-4">
                  <div className="inline-flex items-center justify-center w-12 h-12 rounded-2xl bg-violet-500/20 text-violet-500 mb-2">
                    <Calendar className="h-6 w-6" />
                  </div>
                  <h3 className="text-3xl font-heading font-bold">Quản lý Timeline Thời gian thực</h3>
                  <p className="text-lg text-muted-foreground max-w-2xl">
                    Chỉnh sửa lịch trình kéo thả dễ dàng. Mọi thay đổi lập tức được đồng bộ cho cả team. Tính toán tự động tổng thời gian và thông báo rủi ro chồng chéo.
                  </p>
                </div>
                <div className="w-full md:w-1/3 flex justify-end">
                  <Button size="lg" className="rounded-full shadow-lg hover:shadow-primary/30 gap-2">
                    Khám phá tính năng <ArrowRight className="h-4 w-4" />
                  </Button>
                </div>
              </GlassCard>

            </div>
          </div>
        </section>

        {/* ─── CTA Banner ───────────────────────────────── */}
        <section className="relative w-full py-32 overflow-hidden">
          <div className="container px-4 mx-auto">
            <GlassCard className="relative p-12 md:p-20 text-center overflow-hidden border-primary/30">
              <div className="absolute inset-0 bg-gradient-to-br from-primary/10 via-secondary/10 to-transparent" />

              <div className="relative z-10 max-w-2xl mx-auto flex flex-col items-center">
                <h2 className="text-4xl md:text-6xl font-heading font-black mb-6">Sẵn sàng vươn tầm Sự Kiện?</h2>
                <p className="text-xl text-muted-foreground mb-10">
                  Đăng ký miễn phí ngay hôm nay. Trải nghiệm sức mạnh của thiết kế đẳng cấp và trí tuệ nhân tạo.
                </p>
                <Button asChild size="lg" className="h-16 px-12 rounded-full text-lg font-bold bg-primary text-primary-foreground hover:bg-primary/90 hover:scale-105 transition-all shadow-xl shadow-primary/30">
                  <Link href="/register">
                    Tạo tài khoản miễn phí <Zap className="h-5 w-5 ml-2 fill-current" />
                  </Link>
                </Button>
              </div>
            </GlassCard>
          </div>
        </section>

      </main>
    </div>
  )
}
