import Link from "next/link"
import { Button } from "@/components/ui/button"
import { Calendar, Users, MapPin, Sparkles } from "lucide-react"

export default function LandingPage() {
  return (
    <div className="flex flex-col min-h-screen">
      {/* Header */}
      <header className="px-4 lg:px-6 h-16 flex items-center border-b">
        <Link className="flex items-center justify-center" href="#">
          <Sparkles className="h-6 w-6 text-primary" />
          <span className="ml-2 text-xl font-bold tracking-tighter">BondAI</span>
        </Link>
        <nav className="ml-auto flex gap-4 sm:gap-6">
          <Link className="text-sm font-medium hover:underline underline-offset-4" href="#features">Tính năng</Link>
          <Link className="text-sm font-medium hover:underline underline-offset-4" href="#how-it-works">Cách hoạt động</Link>
        </nav>
      </header>

      <main className="flex-1">
        {/* Hero Section */}
        <section className="w-full py-12 md:py-24 lg:py-32 xl:py-48 bg-gradient-to-b from-blue-50 to-white dark:from-slate-900 dark:to-slate-950">
          <div className="container px-4 md:px-6">
            <div className="flex flex-col items-center space-y-4 text-center">
              <div className="space-y-2">
                <h1 className="text-3xl font-bold tracking-tighter sm:text-4xl md:text-5xl lg:text-6xl/none">
                  Kế hoạch Company Trip hoàn hảo<br />
                  <span className="text-primary">Chỉ trong 1 phút</span>
                </h1>
                <p className="mx-auto max-w-[700px] text-gray-500 md:text-xl dark:text-gray-400">
                  BondAI sử dụng Trí tuệ Nhân tạo để phân tích yêu cầu của bạn, tìm kiếm địa điểm phù hợp nhất, và tự động tạo lịch trình, ngân sách, checklist từ A-Z.
                </p>
              </div>
              <div className="space-x-4">
                <Link href="/plan/new">
                  <Button size="lg" className="h-12 px-8 font-semibold">Bắt đầu tạo kế hoạch ngay</Button>
                </Link>
              </div>
            </div>
          </div>
        </section>

        {/* Features Section */}
        <section id="features" className="w-full py-12 md:py-24 lg:py-32 bg-white dark:bg-slate-950">
          <div className="container px-4 md:px-6">
            <div className="grid gap-10 sm:grid-cols-2 lg:grid-cols-3">
              <div className="flex flex-col items-center space-y-3 text-center">
                <div className="flex h-16 w-16 items-center justify-center rounded-full bg-blue-100 dark:bg-blue-900/20">
                  <MapPin className="h-8 w-8 text-primary" />
                </div>
                <h3 className="text-xl font-bold">Địa điểm chuẩn xác</h3>
                <p className="text-sm text-gray-500 dark:text-gray-400">
                  Phân tích dữ liệu từ Foody, Traveloka để gợi ý nơi phù hợp với quy mô và ngân sách.
                </p>
              </div>
              <div className="flex flex-col items-center space-y-3 text-center">
                <div className="flex h-16 w-16 items-center justify-center rounded-full bg-blue-100 dark:bg-blue-900/20">
                  <Calendar className="h-8 w-8 text-primary" />
                </div>
                <h3 className="text-xl font-bold">Lịch trình chi tiết</h3>
                <p className="text-sm text-gray-500 dark:text-gray-400">
                  Lên timeline rõ ràng từng giờ, có thể tự do chỉnh sửa như một bảng tính Excel.
                </p>
              </div>
              <div className="flex flex-col items-center space-y-3 text-center">
                <div className="flex h-16 w-16 items-center justify-center rounded-full bg-blue-100 dark:bg-blue-900/20">
                  <Users className="h-8 w-8 text-primary" />
                </div>
                <h3 className="text-xl font-bold">Tối ưu cho tập thể</h3>
                <p className="text-sm text-gray-500 dark:text-gray-400">
                  Gợi ý hoạt động Teambuilding, Menu ăn uống và tự động dự toán chi phí.
                </p>
              </div>
            </div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="flex flex-col gap-2 sm:flex-row py-6 w-full shrink-0 items-center px-4 md:px-6 border-t">
        <p className="text-xs text-gray-500 dark:text-gray-400">
          © 2026 BondAI. Mọi quyền được bảo lưu.
        </p>
      </footer>
    </div>
  )
}
